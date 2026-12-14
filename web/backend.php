<?php
/**
 * HELI-Cas public backend — PHP replacement for the FastAPI endpoints.
 *
 * Deployed in the web root next to index.php. The browser JS keeps using
 * the FastAPI paths; footer.php sets window.CAS_API_BASE = 'backend.php?route='
 * so `${API_BASE}/api/status/<id>` becomes backend.php?route=/api/status/<id>.
 *
 *   POST /api/analyze           JSON {fasta, job_name?, email?}  -> 202 JobQueued
 *   POST /api/analyze/upload    multipart file, job_name?, email? -> 202 JobQueued
 *   GET  /api/status/{job_id}   -> JobStatus (+ queue_position, worker_online)
 *   GET  /api/results/{job_id}  -> JobResults | 409 not completed | 404
 *   GET  /api/health            -> service + worker liveness
 *
 * Jobs are executed by the compute worker polling worker.php.
 */

declare(strict_types=1);

// HELICAS_BRIDGE_DIR: PHP-FPM env, or SetEnv in .htaccess on shared hosting (LiteSpeed/Apache)
$bridgeDir = getenv('HELICAS_BRIDGE_DIR') ?: ($_SERVER['HELICAS_BRIDGE_DIR'] ?? __DIR__ . '/../helicas_bridge');
require $bridgeDir . '/bridge_lib.php';

$method = $_SERVER['REQUEST_METHOD'] ?? 'GET';
$route  = '/' . trim((string)($_GET['route'] ?? ''), '/');

if ($route === '/api/analyze' && $method === 'POST') {
    $body = read_json_body();
    if (!isset($body['fasta']) || !is_string($body['fasta'])) {
        fail(422, "Field 'fasta' is required.");
    }
    submit_job($body['fasta'], $body['job_name'] ?? null, $body['email'] ?? null);
} elseif ($route === '/api/analyze/upload' && $method === 'POST') {
    $file = $_FILES['file'] ?? null;
    if (!$file || ($file['error'] ?? UPLOAD_ERR_NO_FILE) !== UPLOAD_ERR_OK) {
        $tooBig = $file && in_array($file['error'], [UPLOAD_ERR_INI_SIZE, UPLOAD_ERR_FORM_SIZE], true);
        fail($tooBig ? 413 : 422, $tooBig ? 'File exceeds maximum size.' : 'No file uploaded.');
    }
    if ((int)$file['size'] > MAX_FASTA_BYTES) {
        fail(413, 'File exceeds maximum size (' . intdiv(MAX_FASTA_BYTES, 1024) . ' KB).');
    }
    $text = (string)file_get_contents($file['tmp_name']);
    if (!mb_check_encoding_safe($text)) {
        fail(422, 'File is not valid UTF-8 / ASCII text.');
    }
    submit_job($text, $_POST['job_name'] ?? null, $_POST['email'] ?? null);
} elseif (preg_match('#^/api/status/([^/]+)$#', $route, $m) && $method === 'GET') {
    job_status($m[1]);
} elseif (preg_match('#^/api/results/([^/]+)$#', $route, $m) && $method === 'GET') {
    job_results($m[1]);
} elseif ($route === '/api/health' && $method === 'GET') {
    $last = worker_last_seen();
    json_out(200, [
        'status'           => 'ok',
        'service'          => 'HELI-Cas API',
        'bridge_version'   => BRIDGE_VERSION,
        'worker_online'    => worker_online(),
        'worker_last_seen' => $last ? gmdate('c', $last) : null,
        'queued'           => count_jobs('queued'),
        'running'          => count_jobs('running'),
    ]);
} else {
    fail(404, 'Not Found');
}

// ── Handlers ─────────────────────────────────────────────────────────────────

function mb_check_encoding_safe(string $s): bool
{
    return function_exists('mb_check_encoding') ? mb_check_encoding($s, 'UTF-8') : (bool)preg_match('//u', $s);
}

function submit_job(string $fasta, $rawName, $rawEmail): void
{
    validate_fasta($fasta);
    $jobName = clean_job_name($rawName);
    $email   = clean_email($rawEmail);
    $ip      = $_SERVER['REMOTE_ADDR'] ?? '';

    $job = with_lock(function () use ($fasta, $jobName, $email, $ip) {
        $queued = list_jobs('queued');
        if (count($queued) >= (int)cfg('max_queued_total')) {
            fail(503, 'The job queue is full right now. Please try again in a little while.');
        }
        $active = 0;
        foreach (array_merge($queued, list_jobs('running')) as $j) {
            if (($j['client_ip'] ?? '') === $ip) {
                $active++;
            }
        }
        if ($active >= (int)cfg('max_active_per_ip')) {
            fail(429, "You already have $active jobs waiting or running. "
                    . 'Please wait for some to finish before submitting more.');
        }
        $job = [
            'job_id'       => new_job_id(),
            'job_name'     => $jobName,
            'email'        => $email,
            'fasta'        => trim($fasta) . "\n",
            'progress'     => '',
            'error_msg'    => null,
            'results'      => null,
            'attempt'      => 0,
            'client_ip'    => $ip,
            'created_at'   => microtime(true),
            'claimed_at'   => null,
            'heartbeat_at' => null,
            'completed_at' => null,
        ];
        return move_job($job, 'queued', 'queued');
    });

    error_log("[helicas] job queued: {$job['job_id']}");
    json_out(202, ['job_id' => $job['job_id'], 'job_name' => $jobName, 'status' => 'queued']);
}

/** Map internal store states to the FastAPI status vocabulary. */
function api_status(string $state): string
{
    return $state === 'done' ? 'completed' : $state;
}

function job_status(string $id): void
{
    $job = find_job($id);
    if ($job === null) {
        fail(404, "Job not found: $id");
    }
    $online   = worker_online();
    $position = queue_position($job);
    $progress = (string)($job['progress'] ?? '');
    if ($job['status'] === 'queued') {
        $progress = $online
            ? 'Queued — position ' . ($position ?? '?') . ' in line. Waiting for a free compute slot…'
            : 'Queued — waiting for the compute server to come online…';
    }
    json_out(200, [
        'job_id'         => $job['job_id'],
        'job_name'       => $job['job_name'] ?? null,
        'status'         => api_status($job['status']),
        'progress'       => $progress,
        'error_msg'      => $job['error_msg'] ?? null,
        'queue_position' => $position,
        'worker_online'  => $online,
    ]);
}

function job_results(string $id): void
{
    $job = find_job($id);
    if ($job === null) {
        fail(404, "Job not found: $id");
    }
    if ($job['status'] !== 'done') {
        fail(409, 'Job is not completed yet (status: ' . api_status($job['status']) . ').');
    }
    $results = $job['results'] ?? [];
    // The pipeline's results carry no length; add it from the stored FASTA so pages opened by
    // the job link (and their exports) can show it. Id = first header token, as the pipeline uses.
    $lengths = [];
    $id = null;
    foreach (preg_split('/\r?\n/', (string)($job['fasta'] ?? '')) as $line) {
        $line = trim($line);
        if ($line === '') {
            continue;
        }
        if ($line[0] === '>') {
            $id = preg_split('/\s+/', trim(substr($line, 1)))[0];
            $lengths[$id] = 0;
        } elseif ($id !== null) {
            $lengths[$id] += strlen(preg_replace('/[^A-Za-z]/', '', $line));
        }
    }
    foreach ($results as &$r) {
        if (!isset($r['length']) && isset($lengths[$r['sequence_id']])) {
            $r['length'] = $lengths[$r['sequence_id']];
        }
    }
    unset($r);
    $nCas    = count(array_filter($results, fn($r) => $r['prediction'] === 'Cas'));
    json_out(200, [
        'job_id'      => $job['job_id'],
        'job_name'    => $job['job_name'] ?? null,
        'status'      => 'completed',
        'results'     => $results,
        'n_sequences' => count($results),
        'n_cas'       => $nCas,
        'n_noncas'    => count($results) - $nCas,
    ]);
}
