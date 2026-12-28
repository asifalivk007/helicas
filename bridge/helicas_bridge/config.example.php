<?php
/**
 * HELI-Cas bridge configuration.
 *
 * Copy to config.php in the same folder (outside the web root) and edit:
 *     cp config.example.php config.php
 *     chmod 640 config.php && sudo chown root:www-data config.php
 */
return [
    // Shared secret for the compute worker. Generate with:  openssl rand -hex 32
    // The same value goes into WORKER_TOKEN in bridge/worker/worker.env.
    'worker_token' => 'CHANGE_ME',

    // Job store (must be writable by the PHP-FPM user, www-data).
    'data_dir' => __DIR__ . '/data',

    // Public site URL, used for the results link in notification emails.
    'public_url' => 'https://heli-cas.abrl.in',

    // SMTP for completion/failure emails. Leave 'host' empty to disable.
    // Gmail: enable 2-step verification, create an App Password, use it below.
    'smtp' => [
        'host'      => '',                 // e.g. 'smtp.gmail.com'
        'port'      => 587,                // 587 = STARTTLS, 465 = implicit TLS
        'secure'    => 'tls',              // 'tls' (587) | 'ssl' (465) | 'none'
        'user'      => '',                 // e.g. 'notify@example.org'
        'pass'      => '',                 // app password
        'from'      => '',                 // usually same as user
        'from_name' => 'HELI-Cas',
    ],

    // A running job with no worker heartbeat for this long is requeued.
    'stale_after_sec' => 900,
    // Claims per job before it is marked failed (crash / reboot protection).
    'max_attempts' => 2,
    // Finished/failed jobs are deleted after this many days.
    'retention_days' => 30,
    // The worker counts as online if it contacted us within this many seconds.
    'worker_online_sec' => 90,

    // Abuse guards on the public submit endpoint.
    'max_queued_total'  => 100,
    'max_active_per_ip' => 10,
    // Completion emails per UTC day: anyone can type anyone's address into the form.
    // Jobs over the limit still run; only the email is skipped. Keep the total below the
    // provider's own limit: about 500 a day for free Gmail, 2,000 for Google Workspace.
    'max_emails_per_address_per_day' => 50,
    'max_emails_total_per_day'       => 450,
];
