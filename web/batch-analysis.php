<?php include 'header.php'; ?>

    <!-- Main Content -->
    <div class="container-fluid" style="margin-top: 76px;">
        <div class="row">
            <!-- Sidebar -->
            <div class="col-md-3 bg-light border-end batch-sidebar">
                <div class="p-3">
                    <h5 class="fw-bold mb-3">Batch Analysis</h5>
                    <div class="list-group list-group-flush">
                        <a href="#upload" class="list-group-item list-group-item-action active">
                            <i class="fas fa-upload me-2"></i>Upload Files
                        </a>
                        <a href="#results" class="list-group-item list-group-item-action">
                            <i class="fas fa-chart-bar me-2"></i>View Results
                        </a>
                    </div>
                </div>
            </div>

            <!-- Main Content Area -->
            <div class="col-md-9">
                <div class="p-4">
                    <!-- Upload Section -->
                    <section id="upload" class="mb-5">
                        <div class="d-flex justify-content-between align-items-center mb-4">
                            <h2 class="fw-bold">Batch File Upload</h2>
                            <div class="btn-group">
                                <button type="button" class="btn btn-outline-primary" id="batchTemplateBtn">
                                    <i class="fas fa-download me-1"></i>Download Template
                                </button>
                                <button type="button" class="btn btn-outline-primary" id="batchHelpBtn"
                                        data-bs-toggle="modal" data-bs-target="#batchHelpModal">
                                    <i class="fas fa-question-circle me-1"></i>Help
                                </button>
                            </div>
                        </div>

                        <div class="row">
                            <div class="col-lg-8">
                                <div class="card shadow border-0">
                                    <div class="card-header bg-primary text-white">
                                        <h5 class="mb-0"><i class="fas fa-cloud-upload-alt me-2"></i>File Upload</h5>
                                    </div>
                                    <div class="card-body">
                                        <div class="upload-zone border border-dashed border-primary rounded p-4 text-center mb-3"
                                             id="batchUploadZone">
                                            <i class="fas fa-cloud-upload-alt fa-3x text-primary mb-3"></i>
                                            <h5>Drag &amp; Drop a Multi-FASTA File Here</h5>
                                            <p class="text-muted mb-3">or click to browse</p>
                                            <input type="file" id="batchFileInput" accept=".fasta,.fa,.txt" style="display: none;">
                                            <button type="button" class="btn btn-primary" id="batchBrowseBtn">
                                                <i class="fas fa-folder-open me-1"></i>Browse File
                                            </button>
                                        </div>

                                        <div id="fileList" class="mb-3" style="display: none;">
                                            <h6 class="fw-bold">Selected File <span class="badge bg-secondary ms-1" id="fileCountBadge">0 sequences</span></h6>
                                            <div id="fileItems" class="list-group list-group-flush"></div>
                                        </div>

                                        <!-- Job Name + Email — same pattern as analysis-section.php -->
                                        <div class="row">
                                            <div class="col-md-6">
                                                <div class="input-group mb-3">
                                                    <span class="input-group-text"><i class="fas fa-hashtag"></i></span>
                                                    <input type="text" class="form-control" placeholder="Job Name (Optional)"
                                                           id="batchJobName" name="jobName" maxlength="120">
                                                </div>
                                            </div>
                                            <div class="col-md-6">
                                                <div class="input-group mb-1">
                                                    <span class="input-group-text"><i class="fas fa-envelope"></i></span>
                                                    <input type="email" class="form-control"
                                                           placeholder="Email (optional)"
                                                           id="batchEmail" name="email" maxlength="254" autocomplete="email">
                                                </div>
                                                <div class="form-text text-muted small mb-3">
                                                    <i class="fas fa-info-circle me-1"></i>
                                                    No e-mail after completion? Use the job link shown after submission (or bookmark this page) to see the results.
                                                </div>
                                            </div>
                                        </div>

                                        <div class="text-center mt-2">
                                            <button type="button" class="btn btn-primary btn-lg px-5" id="batchStartBtn">
                                                <i class="fas fa-play me-2"></i>Start Batch Analysis
                                            </button>
                                        </div>
                                    </div>
                                </div>
                            </div>
                            <div class="col-lg-4">
                                <div class="card border-0 bg-light">
                                    <div class="card-body">
                                        <h6 class="fw-bold text-primary">Upload Guidelines</h6>
                                        <ul class="list-unstyled small">
                                            <li class="mb-2"><i class="fas fa-check text-success me-2"></i>Single multi-FASTA file (<code>.fasta</code>, <code>.fa</code>, <code>.txt</code>)</li>
                                            <li class="mb-2"><i class="fas fa-check text-success me-2"></i>1–5 sequences per file</li>
                                            <li class="mb-2"><i class="fas fa-check text-success me-2"></i>Each sequence 85–2000 aa</li>
                                            <li class="mb-2"><i class="fas fa-check text-success me-2"></i>Max file size 50 KB</li>
                                        </ul>
                                        <div class="small text-muted mt-3">
                                            <i class="fas fa-info-circle me-1"></i>
                                            Each sequence in the file is submitted as a separate single-sequence prediction job; results appear in the table below as they complete.
                                        </div>
                                    </div>
                                </div>
                            </div>
                        </div>
                    </section>

                    <!-- Results Section -->
                    <section id="results">
                        <h2 class="fw-bold mb-4">Batch Results</h2>

                        <div class="card shadow border-0">
                            <div class="card-header bg-dark text-white d-flex justify-content-between align-items-center">
                                <h6 class="mb-0"><i class="fas fa-database me-2"></i>Your Batch Jobs</h6>
                                <button type="button" class="btn btn-sm btn-outline-light" id="batchClearHistoryBtn"
                                        title="Remove local history (does not cancel running jobs)">
                                    <i class="fas fa-trash-alt me-1"></i>Clear History
                                </button>
                            </div>
                            <div class="card-body">
                                <div class="table-responsive">
                                    <table class="table table-hover align-middle mb-0">
                                        <thead>
                                            <tr>
                                                <th>Job ID</th>
                                                <th>Name</th>
                                                <th>File</th>
                                                <th>Status</th>
                                                <th>Started</th>
                                                <th>Duration</th>
                                                <th>Actions</th>
                                            </tr>
                                        </thead>
                                        <tbody id="batchResultsTable">
                                            <tr id="batchEmptyRow">
                                                <td colspan="7" class="text-center text-muted py-4">
                                                    No batch jobs submitted from this browser yet. Upload FASTA files above to get started.
                                                </td>
                                            </tr>
                                        </tbody>
                                    </table>
                                </div>
                            </div>
                        </div>
                    </section>
                </div>
            </div>
        </div>
    </div>

    <!-- Help modal — explains the template contents and batch usage -->
    <div class="modal fade" id="batchHelpModal" tabindex="-1" aria-labelledby="batchHelpModalLabel" aria-hidden="true">
        <div class="modal-dialog modal-lg modal-dialog-scrollable">
            <div class="modal-content">
                <div class="modal-header bg-info text-dark">
                    <h5 class="modal-title" id="batchHelpModalLabel">
                        <i class="fas fa-question-circle me-2"></i>Batch Analysis — Help
                    </h5>
                    <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button>
                </div>
                <div class="modal-body">
                    <h6 class="fw-bold">What the template contains</h6>
                    <p class="mb-3">
                        The <strong>Download Template</strong> button gives you a single
                        <strong>multi-FASTA file</strong> of <strong>5 sequences</strong>, placed in alternating order:
                    </p>
                    <ul class="mb-3 list-unstyled">
                        <li class="mb-2"><span class="badge bg-secondary me-3">Cas</span> 3 Cas proteins (CRISPR-associated endoribonucleases Cas2)</li>
                        <li class="mb-2"><span class="badge bg-success me-3">Non-Cas</span> 2 non-Cas proteins (unrelated controls)</li>
                    </ul>
                    <p class="small text-muted mb-3">
                        <i class="fas fa-bolt me-1"></i>
                        The smallest sequences in the reference set are chosen for faster results.
                    </p>
                    <div class="table-responsive mb-3">
                        <table class="table table-sm align-middle">
                            <thead class="table-light">
                                <tr><th>#</th><th>Label</th><th>Accession</th><th class="text-end">Length</th></tr>
                            </thead>
                            <tbody id="batchHelpTemplateList">
                                <!-- populated by batch-analysis.js -->
                            </tbody>
                        </table>
                    </div>

                    <h6 class="fw-bold mt-4">How to use</h6>
                    <ol class="mb-0">
                        <li>Click <strong>Download Template</strong> to save the multi-FASTA file locally.</li>
                        <li>Drag it into the upload zone (or use <em>Browse File</em>).</li>
                        <li>(Optional) Set a batch <strong>Job Name</strong> — each per-sequence job is labelled <code>&lt;batch name&gt; — &lt;sequence id&gt;</code>.</li>
                        <li>(Optional) Enter an <strong>Email</strong> to receive a completion notice per job.</li>
                        <li>Click <strong>Start Batch Analysis</strong>. Each sequence in the file is submitted as its own single-sequence prediction job. Rows appear in <em>Your Batch Jobs</em> below and update as each job finishes.</li>
                    </ol>

                    <div class="alert alert-warning mt-3 mb-0">
                        <i class="fas fa-exclamation-triangle me-2"></i>
                        Limits: <strong>1–5 sequences per file, each 85–2000 amino acids, max file size 50 KB</strong>. Files that violate these limits are rejected with an error toast (no job created).
                    </div>
                </div>
                <div class="modal-footer">
                    <button type="button" class="btn btn-outline-primary" id="batchHelpDownloadBtn">
                        <i class="fas fa-download me-1"></i>Download Template
                    </button>
                    <button type="button" class="btn btn-secondary" data-bs-dismiss="modal">Close</button>
                </div>
            </div>
        </div>
    </div>

    <script src="js/batch-analysis.js?v=<?= @filemtime(__DIR__ . '/js/batch-analysis.js') ?: 1 ?>"></script>

<?php include 'footer.php'; ?>
