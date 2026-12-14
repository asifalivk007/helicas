<?php
/**
 * TEMPLATE for the footer visitor globe (web/globe-data.php).
 * Copy to umami_config.php in this folder (/var/www/helicas_bridge/, outside the web root):
 *
 *     cp umami_config.example.php umami_config.php
 *     chmod 640 umami_config.php && sudo chown root:www-data umami_config.php
 *
 * umami_config.php is git-ignored and must NEVER be committed.
 * `website_id` is not secret (it is public in header.php as data-website-id) and must be the
 * same id as there; the username/password are secret.
 */
return [
    'username'   => 'CHANGE_ME',
    'password'   => 'CHANGE_ME',
    'website_id' => 'CHANGE_ME',
    'umami_url'  => 'https://analytics.example.org',
];
