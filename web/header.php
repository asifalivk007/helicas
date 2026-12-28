<?php
// Security headers. Sent from here, not from the web server, because the policy needs a new
// nonce for every page and must work the same on Caddy and on Apache/LiteSpeed.
// Inline script blocks run only if they print $nonceAttr; onclick="..." attributes never run:
// add listeners in a .js file instead.
$host     = $_SERVER['HTTP_HOST'] ?? 'localhost';
$is_local = strpos($host, 'localhost') !== false || strpos($host, '127.0.0.1') !== false;
$nonce     = base64_encode(random_bytes(16));
$nonceAttr = 'nonce="' . $nonce . '"';
$umami     = 'https://analytics.example.org';
header("Content-Security-Policy: default-src 'self'"
    . "; script-src 'self' 'nonce-$nonce' $umami"
    . "; style-src 'self' 'unsafe-inline'"
    . "; img-src 'self' data: blob:"
    . "; connect-src 'self' $umami" . ($is_local ? ' http://localhost:8000' : '')
    . "; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'self'");
if (!$is_local) {
    // This host only (no includeSubDomains): other abrl.in sites are not affected.
    header('Strict-Transport-Security: max-age=31536000');
}
?>
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>HELI-Cas: Advanced Cas Protein Classification Tool</title>
    <meta name="description" content="HELI-Cas web server: predicts whether a protein sequence is a CRISPR-associated (Cas) protein, using multi-source sequence, evolutionary, structural and HMM features and a five-fold CatBoost ensemble.">
<?php if (!empty($noindex)): ?>
    <meta name="robots" content="noindex">
<?php endif; ?>
    <!-- Libraries are self-hosted, versions in the file names: no third party can change what runs here -->
    <link href="css/vendor/bootstrap-5.3.0.min.css" rel="stylesheet">
    <link href="css/vendor/fontawesome-6.0.0/css/all.min.css" rel="stylesheet">
    <link href="css/style.css?v=<?= @filemtime(__DIR__ . '/css/style.css') ?: 1 ?>" rel="stylesheet">
    <link href="css/vendor/mitr/mitr.css" rel="stylesheet">
    <!-- HELI-Cas favicon set -->
    <link rel="icon" type="image/x-icon" href="favicon.ico">
    <link rel="icon" type="image/png" sizes="32x32" href="images/helicas-32.png">
    <link rel="icon" type="image/png" sizes="180x180" href="apple-touch-icon.png">
    <link rel="apple-touch-icon" href="apple-touch-icon.png">

    <!-- Optional Umami analytics: set your server and website-id (same id as in umami_config.php)
    <script defer src="https://analytics.example.org/script.js" data-website-id="CHANGE_ME"></script> -->
</head>
<body>
    <!-- Page Loader -->
    <div id="page-loader">
        <div class="loader"></div>
    </div>

    <!-- Navigation -->
    <nav class="navbar navbar-expand-lg navbar-dark bg-primary fixed-top">
        <a href="https://icar.org.in/" title='Visit ICAR webpage' target="_blank" class="navbar-brand d-flex align-items-center ms-2">
            <img src="images/icar.png" style="height:70px;width:55px;padding:0px;margin-top:-8px;margin-bottom:-8px;border-radius:10px;" alt="ICAR Logo">
        </a>
        <div class="container">
            <a class="navbar-brand cas-brand d-flex align-items-center" href="index.php">
                <img src="images/helicas.png" alt="HELI-Cas Logo"
                     style="height:52px;width:auto;margin-right:0.5rem;background:transparent;">
                HELI-Cas
            </a>
            <button class="navbar-toggler" type="button"
                    data-bs-toggle="collapse" data-bs-target="#navbarNav"
                    aria-controls="navbarNav" aria-expanded="false"
                    aria-label="Toggle navigation">
                <span class="navbar-toggler-icon"></span>
            </button>
            <div class="collapse navbar-collapse" id="navbarNav">
                <ul class="navbar-nav ms-auto">
                    <li class="nav-item">
                        <a class="nav-link" href="index.php" data-page="index">Home</a>
                    </li>
                    <li class="nav-item">
                        <a class="nav-link" href="analysis.php" data-page="analysis">Analysis</a>
                    </li>
                    <li class="nav-item">
                        <a class="nav-link" href="batch-analysis.php" data-page="batch-analysis">Batch Analysis</a>
                    </li>
                    <li class="nav-item">
                        <a class="nav-link" href="documentation.php" data-page="documentation">Documentation</a>
                    </li>
                    <li class="nav-item">
                        <a class="nav-link" href="about.php" data-page="about">About</a>
                    </li>
                    <li class="nav-item">
                        <a class="nav-link" href="team.php" data-page="team">Team</a>
                    </li>
                </ul>
            </div>
        </div>
    </nav>