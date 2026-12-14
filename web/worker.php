<?php
/**
 * HELI-Cas worker endpoint — used ONLY by the compute worker.
 *
 * Every request is signed with the shared secret (X-Worker-Time / -Nonce / -Signature;
 * the secret itself is never sent) and every answer carries X-Bridge-Signature, see
 * worker_auth() in bridge_lib.php. All actions are POST with a JSON body; the action is
 * in the query string:
 *
 *   ?action=ping                                 -> {ok, queued, running}
 *   ?action=claim                                -> 200 {job_id, fasta, job_name, attempt} | 204
 *   ?action=heartbeat  {job_id, progress}        -> {ok}
 *   ?action=complete   {job_id, results:[...]}   -> {ok}
 *   ?action=fail       {job_id, error}           -> {ok}
 *   ?action=release    {job_id}                  -> {ok}   (job goes back to the queue)
 */

declare(strict_types=1);

// HELICAS_BRIDGE_DIR: PHP-FPM env, or SetEnv in .htaccess on shared hosting (LiteSpeed/Apache)
$bridgeDir = getenv('HELICAS_BRIDGE_DIR') ?: ($_SERVER['HELICAS_BRIDGE_DIR'] ?? __DIR__ . '/../helicas_bridge');
require $bridgeDir . '/bridge_lib.php';

// ── Auth ─────────────────────────────────────────────────────────────────────

if (($_SERVER['REQUEST_METHOD'] ?? 'GET') !== 'POST') {
    fail(405, 'Use POST.');
}
$action = (string)($_GET['action'] ?? '');
worker_auth($action, (string)file_get_contents('php://input'));

$body     = read_json_body();
$workerId = (string)($body['worker_id'] ?? 'worker');
touch_worker_seen($workerId);

$jobId = (string)($body['job_id'] ?? '');
if (in_array($action, ['heartbeat', 'complete', 'fail', 'release'], true) && !valid_job_id($jobId)) {
    fail(422, 'Missing or invalid job_id.');
}

$notify = [];   // jobs whose submitter should be emailed after the response

switch ($action) {
    case 'ping':
        json_out(200, [
            'ok'             => true,
            'bridge_version' => BRIDGE_VERSION,
            'server_time'    => time(),
            'queued'         => count_jobs('queued'),
            'running'        => count_jobs('running'),
        ]);
        break;

    case 'claim':
        $job = with_lock(function () use ($workerId, &$notify) {
            $notify = requeue_stale_jobs();
            foreach (list_jobs('queued') as $job) {
                $job['attempt']      = (int)($job['attempt'] ?? 0) + 1;
                $job['claimed_at']   = time();
                $job['heartbeat_at'] = time();
                $job['worker_id']    = $workerId;
                $job['progress']     = 'Job picked up by the compute server. Starting pipeline…';
                return move_job($job, 'queued', 'running');
            }
            return null;
        });
        purge_old_jobs();
        if ($job === null) {
            http_response_code(204);
            sign_response(204, '');
        } else {
            error_log("[helicas] job claimed: {$job['job_id']} (attempt {$job['attempt']})");
            json_out(200, [
                'job_id'   => $job['job_id'],
                'job_name' => $job['job_name'] ?? null,
                'fasta'    => $job['fasta'],
                'attempt'  => $job['attempt'],
            ]);
        }
        break;

    case 'heartbeat':
        $progress = substr(trim((string)($body['progress'] ?? '')), 0, 300);
        $ok = with_lock(function () use ($jobId, $progress, $workerId) {
            $job = find_job($jobId);
            if ($job === null || !in_array($job['status'], ['running', 'queued'], true)) {
                return false;
            }
            // A worker still reporting on a job we requeued as stale reclaims it.
            $from = $job['status'];
            $job['heartbeat_at'] = time();
            $job['worker_id']    = $workerId;
            if ($progress !== '') {
                $job['progress'] = $progress;
            }
            move_job($job, $from, 'running');
            return true;
        });
        if (!$ok) {
            fail(409, 'Job is no longer active.');
        }
        json_out(200, ['ok' => true]);
        break;

    case 'complete':
        $rows = $body['results'] ?? null;
        if (!is_array($rows) || !$rows) {
            fail(422, 'results must be a non-empty list.');
        }
        $clean = [];
        foreach ($rows as $row) {
            $r = clean_result_row($row);
            if ($r === null) {
                fail(422, 'Malformed result row: ' . substr(json_encode($row), 0, 200));
            }
            $clean[] = $r;
        }
        $res = with_lock(function () use ($jobId, $clean) {
            $job = find_job($jobId);
            if ($job === null) {
                return 'missing';
            }
            if ($job['status'] === 'done') {
                return 'duplicate';            // idempotent re-delivery from the outbox
            }
            $from = $job['status'];
            $job['results']      = $clean;
            $job['error_msg']    = null;
            $job['progress']     = '';
            $job['completed_at'] = time();
            return move_job($job, $from, 'done');
        });
        if ($res === 'missing') {
            fail(404, "Job not found: $jobId");
        }
        json_out(200, ['ok' => true, 'duplicate' => $res === 'duplicate']);
        if (is_array($res)) {
            error_log("[helicas] job completed: $jobId");
            $notify[] = $res;
        }
        break;

    case 'fail':
        $error = trim((string)($body['error'] ?? 'Unknown error'));
        $error = substr($error !== '' ? $error : 'Unknown error', -2000);
        $res = with_lock(function () use ($jobId, $error) {
            $job = find_job($jobId);
            if ($job === null) {
                return 'missing';
            }
            if (in_array($job['status'], ['done', 'failed'], true)) {
                return 'duplicate';
            }
            $from = $job['status'];
            $job['error_msg']    = $error;
            $job['progress']     = '';
            $job['completed_at'] = time();
            return move_job($job, $from, 'failed');
        });
        if ($res === 'missing') {
            fail(404, "Job not found: $jobId");
        }
        json_out(200, ['ok' => true, 'duplicate' => $res === 'duplicate']);
        if (is_array($res)) {
            error_log("[helicas] job failed: $jobId");
            $notify[] = $res;
        }
        break;

    case 'release':
        with_lock(function () use ($jobId) {
            $job = find_job($jobId);
            if ($job !== null && $job['status'] === 'running') {
                // A clean shutdown should not count against the retry budget.
                $job['attempt']  = max(0, (int)($job['attempt'] ?? 1) - 1);
                $job['progress'] = '';
                move_job($job, 'running', 'queued');
            }
        });
        error_log("[helicas] job released back to queue: $jobId");
        json_out(200, ['ok' => true]);
        break;

    default:
        fail(404, 'Unknown action.');
}

// ── Email after the worker has its response ──────────────────────────────────

if ($notify) {
    finish_response();
    foreach ($notify as $job) {
        notify_job_finished($job);
    }
}

/**
 * Requeue running jobs whose heartbeat is older than stale_after_sec, or
 * fail them once they have used up max_attempts. Call under with_lock.
 * Returns the jobs that were failed (for email notification).
 */
function requeue_stale_jobs(): array
{
    $failed = [];
    $cutoff = time() - (int)cfg('stale_after_sec');
    foreach (list_jobs('running') as $job) {
        if ((int)($job['heartbeat_at'] ?? 0) >= $cutoff) {
            continue;
        }
        $attempts = (int)($job['attempt'] ?? 1);
        if ($attempts >= (int)cfg('max_attempts')) {
            $job['error_msg']    = "The compute server stopped responding while running this job "
                                 . "($attempts attempts). Please resubmit.";
            $job['progress']     = '';
            $job['completed_at'] = time();
            $failed[] = move_job($job, 'running', 'failed');
            error_log("[helicas] stale job failed: {$job['job_id']}");
        } else {
            $job['progress'] = '';
            move_job($job, 'running', 'queued');
            error_log("[helicas] stale job requeued: {$job['job_id']}");
        }
    }
    return $failed;
}
