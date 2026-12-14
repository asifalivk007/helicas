# Web server: job queue and compute worker

```
Browser ──HTTPS──> web host (PHP)
                     web/backend.php        public API: submit, status, results
                     web/worker.php         API for the worker (signed requests)
                     helicas_bridge/        library, config and job store, outside the web root
                          ▲
                          │ the worker asks for jobs over HTTPS; the compute server opens no ports
Compute server:  worker/helicas_worker.py  →  app/predict_from_fasta.py
```

A submitted job goes to `queued/`. The worker claims it (`running/`), reports its progress, and returns the result (`done/`) or an error
(`failed/`). If the submitter gave an address, the web host sends an e-mail. A running job without a sign of life from the worker for 15 minutes
returns to the queue.

## Web host

Needs PHP 8.1 or later.

1. Copy `web/` to the web root and `bridge/helicas_bridge/` to a folder **outside** it, by default one level above the web root
   (other places: environment variable `HELICAS_BRIDGE_DIR`).
2. Create the configuration and the job store:

   ```bash
   cd /var/www/helicas_bridge
   cp config.example.php config.php
   openssl rand -hex 32                     # value for worker_token
   mkdir data
   chown -R root:www-data . && chmod 640 config.php
   chown www-data:www-data data && chmod 770 data
   ```

   Set `worker_token`, `public_url` and, for e-mails, `smtp` in `config.php`.
3. Optional visitor globe: copy `umami_config.example.php` to `umami_config.php`, fill it in, and set the analytics tag in `web/header.php`
   and the share link in `web/footer.php`.

**Never publish `config.php`, `umami_config.php` or `worker.env`.**

Apache and LiteSpeed read `web/.htaccess`. Caddy ignores it; use these rules in the site block:

```
    @hidden path_regexp hidden (?i)(/\.|\.(md|json|log|py|sh|bak|ini|env|orig)$|^/data(/|$))
    respond @hidden 404
    @txt {
        path *.txt
        not path /robots.txt
    }
    respond @txt 404
    header {
        X-Content-Type-Options nosniff
        X-Frame-Options SAMEORIGIN
        Referrer-Policy strict-origin-when-cross-origin
        Permissions-Policy "geolocation=(), microphone=(), camera=()"
        -Server
    }
    php_fastcgi unix//run/php/php8.3-fpm.sock {
        try_files {path} {path}/index.php =404
    }
```

## Compute server

Install HELI-Cas with its containers and databases first ([main README](../README.md)).

```bash
cd bridge/worker
cp worker.env.example worker.env && chmod 600 worker.env      # BRIDGE_URL, WORKER_TOKEN, CAS_BASE, CAS_PYTHON
python3 helicas_worker.py --selftest                          # files, containers, databases, Python packages
python3 helicas_worker.py --selftest --run ../../examples/example_1.fasta
python3 helicas_worker.py --ping                              # connection and signatures
```

To run it as a service, set the user and the paths in `helicas-worker.service`, then:

```bash
sudo cp helicas-worker.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now helicas-worker
journalctl -u helicas-worker -f
```

The default is two jobs at a time with eight threads each (`MAX_PARALLEL`, `THREADS_PER_JOB` in the service file).

## Authentication

The token is never sent. Every request carries a time, a one-time number and an HMAC-SHA256 signature over them, the action and the body;
`worker.php` accepts a number once and only within 300 seconds, and signs its answers, which the worker checks. Both clocks must be
synchronized.
