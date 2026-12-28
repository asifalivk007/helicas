<?php $noindex = true;   // job result pages are private links: keep them out of search engines
include 'header.php'; ?>

    <!-- Compact header strip: shows the job ID the user came here to view.
         The actual results table + chart below are reused verbatim from
         results-section.php; hydration is driven by restoreJobFromURL()
         in js/script.js (runs on DOMContentLoaded). -->
    <section class="section-padding bg-light pb-0">
        <div class="container">
            <div class="text-center" style="margin-top: 2.5rem;">
                <h2 class="display-6 fw-bold mb-3">Job Results</h2>
                <p class="mb-2">
                    <span class="badge bg-info text-dark fs-6 py-2 px-3 job-id-badge">
                        <i class="fas fa-fingerprint me-2"></i>
                        Job ID: <code id="viewJobId" class="text-dark ms-1">—</code>
                    </span>
                </p>
                <!-- Filled by showJobGone() in js/script.js when the status API answers
                     404: the job was purged after the retention window, or the id is wrong.
                     Without this the page sat empty with nothing to explain why. -->
                <div id="jobGoneAlert" class="alert alert-warning mx-auto mt-3 mb-0 text-start"
                     style="display: none; max-width: 640px;"></div>
                <p class="mt-3 mb-0">
                    <a href="analysis.php" class="btn btn-primary me-2">
                        <i class="fas fa-play me-1"></i>New analysis
                    </a>
                    <a href="batch-analysis.php" class="btn btn-outline-primary">
                        <i class="fas fa-list me-1"></i>Batch analysis
                    </a>
                </p>
            </div>
        </div>
    </section>

<?php include 'results-section.php'; ?>

    <script <?= $nonceAttr ?>>
        // Fill the Job ID badge from the URL ?job_id=... param. The
        // results table / summary chart / export buttons are hydrated by
        // restoreJobFromURL() in js/script.js (which runs on
        // DOMContentLoaded and polls /api/status/{id} until terminal).
        (function () {
            const jid = new URLSearchParams(window.location.search).get('job_id');
            const el  = document.getElementById('viewJobId');
            if (el && jid) el.textContent = jid;
            if (!jid) {
                const c = document.getElementById('resultsContainer');
                const sec = document.getElementById('results');
                if (sec) sec.style.display = 'block';
                if (c) {
                    c.style.display = '';
                    c.innerHTML = '<div class="alert alert-warning text-center">'
                        + 'No <code>job_id</code> in the URL. Open this page from the '
                        + '<a href="batch-analysis.php">batch results</a> list.'
                        + '</div>';
                }
            }
        })();
    </script>

<?php include 'footer.php'; ?>
