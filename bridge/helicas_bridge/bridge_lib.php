<?php
/**
 * HELI-Cas polling bridge — shared library.
 *
 * Lives OUTSIDE the web root (e.g. /var/www/helicas_bridge/bridge_lib.php).
 * Included by backend.php (public, browser-facing) and worker.php
 * (token-protected, used only by the compute worker).
 *
 * Job store
 * ---------
 * One JSON file per job, moved between state directories:
 *
 *     <data_dir>/jobs/queued/<job_id>.json
 *     <data_dir>/jobs/running/<job_id>.json
 *     <data_dir>/jobs/done/<job_id>.json
 *     <data_dir>/jobs/failed/<job_id>.json
 *
 * All mutations happen under one global flock (data/.lock), so state
 * transitions are serialised. Files are written via tmp + rename(), so
 * lock-free readers (status polling) always see a complete file.
 */

declare(strict_types=1);

// ── Config ───────────────────────────────────────────────────────────────────

const BRIDGE_VERSION = '1.1.0';   // 1.1: signed worker requests/responses (worker >= 1.2.0)
const JOB_STATES     = ['queued', 'running', 'done', 'failed'];
const SIG_MAX_SKEW   = 300;       // seconds a signed worker request stays valid

// Submission limits — must match api/config.py and js/script.js.
const MAX_SEQUENCES   = 1;
const MIN_SEQ_LENGTH  = 85;
const MAX_SEQ_LENGTH  = 2000;
const MAX_FASTA_BYTES = 10 * 1024;

function cfg(string $key, $default = null)
{
    static $config = null;
    if ($config === null) {
        $file = __DIR__ . '/config.php';
        if (!is_file($file)) {
            fail(500, 'Bridge is not configured (config.php missing).');
        }
        $config = require $file;
        $config += [
            'data_dir'          => __DIR__ . '/data',
            'public_url'        => '',
            'worker_token'      => '',
            'smtp'              => [],
            'stale_after_sec'   => 900,
            'max_attempts'      => 2,
            'retention_days'    => 30,
            'worker_online_sec' => 90,
            'max_queued_total'  => 100,
            'max_active_per_ip' => 10,
            'max_emails_per_address_per_day' => 50,
            'max_emails_total_per_day'       => 450,   // free Gmail stops at about 500
        ];
    }
    return $config[$key] ?? $default;
}

// ── HTTP helpers ─────────────────────────────────────────────────────────────

function json_out(int $code, $data): void
{
    $out = (string)json_encode($data, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE);
    http_response_code($code);
    header('Content-Type: application/json; charset=utf-8');
    header('Cache-Control: no-store');
    sign_response($code, $out);
    echo $out;
}

// ── Worker authentication ────────────────────────────────────────────────────
//
// The worker never sends the token. It signs "req\n<action>\n<time>\n<nonce>\n<sha256(body)>"
// with HMAC-SHA256 (key = worker_token); we accept each nonce once, within SIG_MAX_SKEW
// seconds, and sign every answer as "resp\n<request signature>\n<status>\n<sha256(body)>"
// so the worker can tell our answers from those of any other server.

/** HMAC-SHA256 of the parts joined by newlines; must match sign() in helicas_worker.py. */
function sign(string ...$parts): string
{
    return hash_hmac('sha256', implode("\n", $parts), (string)cfg('worker_token'));
}

/** Signature of the authenticated worker request being answered (set by worker_auth()). */
function worker_request_signature(?string $set = null): ?string
{
    static $sig = null;
    if ($set !== null) {
        $sig = $set;
    }
    return $sig;
}

/** Add X-Bridge-Signature to an answer to an authenticated worker request. */
function sign_response(int $code, string $body): void
{
    $reqSig = worker_request_signature();
    if ($reqSig !== null) {
        header('X-Bridge-Signature: ' . sign('resp', $reqSig, (string)$code, hash('sha256', $body)));
    }
}

/** Verify the signed worker request or stop with 403/401 (unsigned: we cannot vouch yet). */
function worker_auth(string $action, string $rawBody): void
{
    $token = (string)cfg('worker_token');
    $ts    = (string)($_SERVER['HTTP_X_WORKER_TIME'] ?? '');
    $nonce = (string)($_SERVER['HTTP_X_WORKER_NONCE'] ?? '');
    $sig   = strtolower((string)($_SERVER['HTTP_X_WORKER_SIGNATURE'] ?? ''));
    if ($token === '' || $token === 'CHANGE_ME' || !ctype_digit($ts)
        || !preg_match('/^[0-9a-f]{32}$/', $nonce)
        || !hash_equals(sign('req', $action, $ts, $nonce, hash('sha256', $rawBody)), $sig)) {
        fail(403, 'Forbidden');
    }
    if (abs(time() - (int)$ts) > SIG_MAX_SKEW) {
        fail(401, 'Request time is outside the allowed window; check the worker clock (NTP).');
    }
    if (!claim_nonce($nonce)) {
        fail(403, 'Forbidden');       // replayed request
    }
    worker_request_signature($sig);
}

/** Record a nonce; false if it was seen before. Old nonces expire with the time window. */
function claim_nonce(string $nonce): bool
{
    $dir = data_dir() . '/nonces';
    if (!is_dir($dir) && !@mkdir($dir, 0770, true) && !is_dir($dir)) {
        fail(500, 'Job store is not writable.');
    }
    $fh = @fopen("$dir/$nonce", 'x');           // atomic: fails if the file exists
    if ($fh === false) {
        return false;
    }
    fclose($fh);
    if (random_int(1, 50) === 1) {               // occasional cleanup
        foreach (glob("$dir/*") ?: [] as $path) {
            if ((int)@filemtime($path) < time() - 2 * SIG_MAX_SKEW) {
                @unlink($path);
            }
        }
    }
    return true;
}

/** FastAPI-style error: {"detail": "..."} and stop. */
function fail(int $code, string $detail): void
{
    json_out($code, ['detail' => $detail]);
    exit;
}

function read_json_body(): array
{
    $raw = file_get_contents('php://input');
    if ($raw === false || trim($raw) === '') {
        return [];
    }
    $data = json_decode($raw, true);
    if (!is_array($data)) {
        fail(422, 'Request body must be a JSON object.');
    }
    return $data;
}

/**
 * Flush the HTTP response to the client and keep running (PHP-FPM or LiteSpeed).
 * Used so the worker never waits for SMTP.
 */
function finish_response(): void
{
    if (function_exists('fastcgi_finish_request')) {
        fastcgi_finish_request();
    } elseif (function_exists('litespeed_finish_request')) {
        litespeed_finish_request();
    } else {
        @ob_end_flush();
        @flush();
    }
}

// ── Job store ────────────────────────────────────────────────────────────────

function data_dir(): string
{
    return rtrim((string)cfg('data_dir'), '/\\');
}

function ensure_store(): void
{
    foreach (JOB_STATES as $state) {
        $dir = data_dir() . "/jobs/$state";
        if (!is_dir($dir) && !@mkdir($dir, 0770, true) && !is_dir($dir)) {
            fail(500, 'Job store is not writable.');
        }
    }
}

function valid_job_id(string $id): bool
{
    return (bool)preg_match('/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/', $id);
}

function new_job_id(): string
{
    $b = random_bytes(16);
    $b[6] = chr((ord($b[6]) & 0x0f) | 0x40);
    $b[8] = chr((ord($b[8]) & 0x3f) | 0x80);
    return vsprintf('%s%s-%s-%s-%s-%s%s%s', str_split(bin2hex($b), 4));
}

function job_path(string $state, string $id): string
{
    return data_dir() . "/jobs/$state/$id.json";
}

/** Run $fn while holding the global store lock. */
function with_lock(callable $fn)
{
    ensure_store();
    $fh = fopen(data_dir() . '/.lock', 'c');
    if ($fh === false) {
        fail(500, 'Could not open job store lock.');
    }
    flock($fh, LOCK_EX);
    try {
        return $fn();
    } finally {
        flock($fh, LOCK_UN);
        fclose($fh);
    }
}

function write_json_atomic(string $path, array $data): void
{
    $tmp = $path . '.tmp' . bin2hex(random_bytes(4));
    if (file_put_contents($tmp, json_encode($data, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE)) === false) {
        fail(500, 'Could not write job file.');
    }
    if (!rename($tmp, $path)) {
        @unlink($tmp);
        fail(500, 'Could not commit job file.');
    }
}

function read_json_file(string $path): ?array
{
    $raw = @file_get_contents($path);
    if ($raw === false) {
        return null;
    }
    $data = json_decode($raw, true);
    return is_array($data) ? $data : null;
}

/** Locate a job in any state. Returns the job array (with 'status') or null. */
function find_job(string $id): ?array
{
    if (!valid_job_id($id)) {
        return null;
    }
    // Two passes: a job moved between states mid-scan is caught on the retry.
    for ($pass = 0; $pass < 2; $pass++) {
        foreach (JOB_STATES as $state) {
            $job = read_json_file(job_path($state, $id));
            if ($job !== null) {
                $job['status'] = $state;
                return $job;
            }
        }
    }
    return null;
}

/** Write $job into state $to, removing it from $from (call under with_lock). */
function move_job(array $job, string $from, string $to): array
{
    $job['status'] = $to;
    write_json_atomic(job_path($to, $job['job_id']), $job);
    if ($from !== $to) {
        @unlink(job_path($from, $job['job_id']));
    }
    return $job;
}

/** All jobs in one state, oldest first. */
function list_jobs(string $state): array
{
    $jobs = [];
    foreach (glob(data_dir() . "/jobs/$state/*.json") ?: [] as $path) {
        $job = read_json_file($path);
        if ($job !== null) {
            $job['status'] = $state;
            $jobs[] = $job;
        }
    }
    usort($jobs, fn($a, $b) => ($a['created_at'] ?? 0) <=> ($b['created_at'] ?? 0));
    return $jobs;
}

function count_jobs(string $state): int
{
    return count(glob(data_dir() . "/jobs/$state/*.json") ?: []);
}

/** 1-based position of a queued job in the queue, or null. */
function queue_position(array $job): ?int
{
    if (($job['status'] ?? '') !== 'queued') {
        return null;
    }
    $pos = 1;
    foreach (list_jobs('queued') as $q) {
        if ($q['job_id'] === $job['job_id']) {
            return $pos;
        }
        $pos++;
    }
    return null;
}

/** Delete done/failed jobs older than retention_days (at most once an hour). */
function purge_old_jobs(): void
{
    $marker = data_dir() . '/.last_purge';
    if (is_file($marker) && time() - (int)filemtime($marker) < 3600) {
        return;
    }
    @touch($marker);
    $cutoff = time() - 86400 * (int)cfg('retention_days');
    foreach (['done', 'failed'] as $state) {
        foreach (glob(data_dir() . "/jobs/$state/*.json") ?: [] as $path) {
            if ((int)filemtime($path) < $cutoff) {
                @unlink($path);
            }
        }
    }
}

// ── Worker liveness ──────────────────────────────────────────────────────────

function touch_worker_seen(string $workerId): void
{
    ensure_store();
    write_json_atomic(data_dir() . '/worker_seen.json', [
        'worker_id' => substr($workerId, 0, 64),
        'last_seen' => time(),
    ]);
}

function worker_last_seen(): ?int
{
    $seen = read_json_file(data_dir() . '/worker_seen.json');
    return $seen ? (int)$seen['last_seen'] : null;
}

function worker_online(): bool
{
    $last = worker_last_seen();
    return $last !== null && time() - $last <= (int)cfg('worker_online_sec');
}

// ── Validation (ports of api/main.py helpers) ────────────────────────────────

/** Cap a string at $len characters (mbstring is optional on the server). */
function str_cap(string $s, int $len): string
{
    return function_exists('mb_substr') ? mb_substr($s, 0, $len) : substr($s, 0, $len);
}

/** Port of _validate_fasta(): structural + size + count + length limits. */
function validate_fasta(string $text): void
{
    if (trim($text) === '') {
        fail(422, 'Empty FASTA input.');
    }
    if (strpos($text, '>') === false) {
        fail(422, "Input does not appear to be FASTA format (no '>' header found).");
    }
    if (strlen($text) > MAX_FASTA_BYTES) {
        fail(413, 'FASTA exceeds maximum size (' . intdiv(MAX_FASTA_BYTES, 1024) . ' KB).');
    }

    $lengths = [];
    $current = null;
    foreach (preg_split('/\r\n|\r|\n/', $text) as $raw) {
        $line = trim($raw);
        if ($line === '') {
            continue;
        }
        if ($line[0] === '>') {
            if ($current !== null) {
                $lengths[] = $current;
            }
            $current = 0;
        } else {
            if ($current === null) {
                fail(422, "Sequence data found before any '>' header.");
            }
            $current += preg_match_all('/[A-Za-z]/', $line);
        }
    }
    if ($current !== null) {
        $lengths[] = $current;
    }

    if (!$lengths) {
        fail(422, 'No sequences found in FASTA input.');
    }
    if (count($lengths) > MAX_SEQUENCES) {
        fail(422, 'At most ' . MAX_SEQUENCES . ' sequence per submission is allowed (found ' . count($lengths) . ').');
    }
    foreach ($lengths as $len) {
        if ($len < MIN_SEQ_LENGTH) {
            fail(422, "Sequence too short ($len aa). Minimum length is " . MIN_SEQ_LENGTH . ' aa.');
        }
        if ($len > MAX_SEQ_LENGTH) {
            fail(422, "Sequence too long ($len aa). Maximum length is " . MAX_SEQ_LENGTH . ' aa.');
        }
    }
}

/** Port of _clean_job_name(): trim, cap at 120 chars, null if empty. */
function clean_job_name($raw): ?string
{
    if ($raw === null) {
        return null;
    }
    $name = trim((string)$raw);
    return $name === '' ? null : str_cap($name, 120);
}

/** Port of _clean_email(): trim, light validation, null if empty. */
function clean_email($raw): ?string
{
    if ($raw === null) {
        return null;
    }
    $addr = trim((string)$raw);
    if ($addr === '') {
        return null;
    }
    $at = strpos($addr, '@');
    if ($at === false || strpos(substr($addr, $at + 1), '.') === false || preg_match('/[\s<>,;]/', $addr)) {
        fail(422, 'Invalid email address.');
    }
    if (strlen($addr) > 254) {
        fail(422, 'Email address is too long.');
    }
    return $addr;
}

/** Validate one SequenceResult (api/models.py) coming from the worker. */
function clean_result_row($row): ?array
{
    if (!is_array($row)
        || !isset($row['sequence_id'], $row['prediction'], $row['probability'], $row['fold_votes'])
        || !in_array($row['prediction'], ['Cas', 'Non-Cas'], true)
        || !is_numeric($row['probability']) || !is_numeric($row['fold_votes'])) {
        return null;
    }
    $prob  = (float)$row['probability'];
    $votes = (int)$row['fold_votes'];
    if ($prob < 0 || $prob > 1 || $votes < 0 || $votes > 5) {
        return null;
    }
    return [
        'sequence_id' => str_cap((string)$row['sequence_id'], 500),
        'prediction'  => $row['prediction'],
        'probability' => $prob,
        'fold_votes'  => $votes,
    ];
}

// ── Email (port of api/mailer.py) ────────────────────────────────────────────

function mailer_enabled(): bool
{
    $smtp = cfg('smtp', []);
    return !empty($smtp['host']);
}

function job_label(array $job): string
{
    $name = trim((string)($job['job_name'] ?? ''));
    return $name !== '' ? $name : $job['job_id'];
}

function results_link(string $jobId): string
{
    $base = rtrim((string)cfg('public_url'), '/');
    return $base !== '' ? "$base/view-job.php?job_id=$jobId" : "(job id: $jobId)";
}

/**
 * Counter key for an address: a keyed hash, so the file holds no addresses. Spellings that
 * reach the same mailbox (case, "+tag", Gmail dots) share one key.
 */
function mail_key(string $addr): string
{
    $addr   = strtolower(trim($addr));
    $at     = (int)strrpos($addr, '@');
    $local  = explode('+', substr($addr, 0, $at), 2)[0];
    $domain = substr($addr, $at + 1);
    if ($domain === 'gmail.com' || $domain === 'googlemail.com') {
        $local  = str_replace('.', '', $local);
        $domain = 'gmail.com';
    }
    return sign('mail', "$local@$domain");
}

/**
 * Anyone can type anyone's address into the form, so emails are capped per address and in
 * total per UTC day. $change = +1 books one email and returns how many are left today for
 * this address, or null when a cap is reached; -1 gives back one that could not be sent.
 */
function mail_quota(string $addr, int $change): ?int
{
    return with_lock(function () use ($addr, $change): ?int {
        $file  = data_dir() . '/mail_count.json';
        $today = gmdate('Y-m-d');
        $count = read_json_file($file);
        if (($count['day'] ?? '') !== $today) {
            $count = ['day' => $today, 'total' => 0, 'to' => []];
        }
        $key  = mail_key($addr);
        $max  = (int)cfg('max_emails_per_address_per_day');
        $sent = (int)($count['to'][$key] ?? 0);
        if ($change > 0 && ($sent >= $max || $count['total'] >= (int)cfg('max_emails_total_per_day'))) {
            return null;
        }
        $count['to'][$key] = max(0, $sent + $change);
        $count['total']    = max(0, $count['total'] + $change);
        write_json_atomic($file, $count);
        return $max - $count['to'][$key];
    });
}

/** Fire-and-forget notification for a job that just reached done/failed. */
function notify_job_finished(array $job): void
{
    $to = trim((string)($job['email'] ?? ''));
    if ($to === '' || !mailer_enabled()) {
        return;
    }
    $id    = $job['job_id'];
    $label = job_label($job);
    $name  = ($job['job_name'] ?? '') !== '' ? $job['job_name'] : '(unnamed)';

    if ($job['status'] === 'done') {
        $results = $job['results'] ?? [];
        $nCas    = count(array_filter($results, fn($r) => ($r['prediction'] ?? '') === 'Cas'));
        $subject = "[HELI-Cas] Job '$label' completed";
        $body    = "Your HELI-Cas job has finished.\n\n"
                 . "Job ID:    $id\n"
                 . "Job name:  $name\n"
                 . 'Sequences: ' . count($results) . "\n"
                 . "Cas:       $nCas\n"
                 . 'Non-Cas:   ' . (count($results) - $nCas) . "\n\n"
                 . 'View results: ' . results_link($id) . "\n"
                 // Read from the config so the promise in the mail always matches
                 // what purge_old_jobs() actually does.
                 . 'This link works for ' . (int)cfg('retention_days')
                 . " days after the job finished; after that the results are deleted.\n\n"
                 . "-- HELI-Cas\n";
    } elseif ($job['status'] === 'failed') {
        $err = trim((string)($job['error_msg'] ?? '(no error message recorded)'));
        if (strlen($err) > 1500) {
            $err = substr($err, 0, 1500) . "\n...(truncated)";
        }
        $subject = "[HELI-Cas] Job '$label' failed";
        $body    = "Your HELI-Cas job did not complete successfully.\n\n"
                 . "Job ID:   $id\n"
                 . "Job name: $name\n\n"
                 . "Error:\n$err\n\n"
                 . 'If the error message is not self-explanatory, reply to this email '
                 . "with the job ID so we can investigate.\n\n"
                 . "-- HELI-Cas\n";
    } else {
        return;
    }

    $left = mail_quota($to, +1);
    if ($left === null) {
        error_log("[helicas] [$id] notification email skipped: daily limit reached");
        return;
    }
    if ($left === 0) {
        $body .= "\nThis is the last HELI-Cas email to this address today (daily limit). Further jobs\n"
               . "still run; open them with the job link shown when you submitted them.\n";
    }

    for ($attempt = 1; $attempt <= 3; $attempt++) {
        try {
            smtp_send($to, $subject, $body);
            error_log("[helicas] [$id] notification email sent");
            return;
        } catch (Throwable $e) {
            error_log("[helicas] [$id] email attempt $attempt/3 failed: " . $e->getMessage());
            if ($e->getCode() === 5) {          // permanent SMTP error — don't retry
                break;
            }
            if ($attempt < 3) {
                sleep(2 ** $attempt);
            }
        }
    }
    mail_quota($to, -1);                        // nothing was sent
}

/**
 * Minimal SMTP client (AUTH LOGIN over STARTTLS on 587 or implicit TLS on 465).
 * Throws RuntimeException; code 5 marks a permanent (5xx) failure.
 */
function smtp_send(string $to, string $subject, string $body): void
{
    $smtp   = cfg('smtp', []);
    $host   = (string)$smtp['host'];
    $port   = (int)($smtp['port'] ?? 587);
    $secure = strtolower((string)($smtp['secure'] ?? 'tls'));   // 'tls' | 'ssl' | 'none'
    $user   = (string)($smtp['user'] ?? '');
    $pass   = (string)($smtp['pass'] ?? '');
    $from   = (string)($smtp['from'] ?? $user);
    $fromName = (string)($smtp['from_name'] ?? 'HELI-Cas');

    $to = str_replace(["\r", "\n"], '', $to);
    $remote = ($secure === 'ssl' ? 'ssl://' : 'tcp://') . "$host:$port";
    $sock = @stream_socket_client($remote, $errno, $errstr, 20);
    if (!$sock) {
        $why = $errstr !== '' ? $errstr : (error_get_last()['message'] ?? 'unknown error');
        throw new RuntimeException("connect $remote failed: $why");
    }
    stream_set_timeout($sock, 30);

    $expect = function (array $codes) use ($sock): string {
        $resp = '';
        while (($line = fgets($sock, 1024)) !== false) {
            $resp .= $line;
            if (strlen($line) < 4 || $line[3] === ' ') {
                break;
            }
        }
        $code = (int)substr($resp, 0, 3);
        if (!in_array($code, $codes, true)) {
            throw new RuntimeException('SMTP: ' . trim($resp), $code >= 500 ? 5 : 4);
        }
        return $resp;
    };
    $send = function (string $cmd, array $codes) use ($sock, $expect): string {
        fwrite($sock, $cmd . "\r\n");
        return $expect($codes);
    };

    try {
        $expect([220]);
        $ehloHost = parse_url((string)cfg('public_url'), PHP_URL_HOST) ?: 'localhost';
        $send("EHLO $ehloHost", [250]);
        if ($secure === 'tls') {
            $send('STARTTLS', [220]);
            if (!@stream_socket_enable_crypto($sock, true,
                    STREAM_CRYPTO_METHOD_TLSv1_2_CLIENT | STREAM_CRYPTO_METHOD_TLSv1_3_CLIENT)) {
                $why = error_get_last()['message'] ?? 'unknown error';
                throw new RuntimeException("STARTTLS negotiation failed: $why");
            }
            $send("EHLO $ehloHost", [250]);
        }
        if ($user !== '') {
            $send('AUTH LOGIN', [334]);
            $send(base64_encode($user), [334]);
            $send(base64_encode($pass), [235]);
        }
        $send("MAIL FROM:<$from>", [250]);
        $send("RCPT TO:<$to>", [250, 251]);
        $send('DATA', [354]);

        $domain  = substr(strrchr($from, '@') ?: '@localhost', 1);
        $headers = [
            'From: =?UTF-8?B?' . base64_encode($fromName) . "?= <$from>",
            "To: <$to>",
            'Subject: =?UTF-8?B?' . base64_encode($subject) . '?=',
            'Date: ' . date('r'),
            'Message-ID: <' . bin2hex(random_bytes(12)) . "@$domain>",
            'MIME-Version: 1.0',
            'Content-Type: text/plain; charset=UTF-8',
            'Content-Transfer-Encoding: 8bit',
        ];
        $text = str_replace(["\r\n", "\r"], "\n", $body);
        $text = preg_replace('/^\./m', '..', $text);           // dot-stuffing
        $msg  = implode("\r\n", $headers) . "\r\n\r\n" . str_replace("\n", "\r\n", $text);
        fwrite($sock, $msg . "\r\n.\r\n");
        $expect([250]);
        $send('QUIT', [221]);
    } finally {
        fclose($sock);
    }
}
