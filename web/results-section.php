    <!-- Results Section -->
    <!-- hidden until a job is submitted or opened by its link (script.js shows it) -->
    <section id="results" class="section-padding" style="display: none;">
        <div class="container">
            <div class="row">
                <div class="col-12">
                    <div class="section-header text-center mb-5">
                        <h2 class="display-5 fw-bold">Analysis Results</h2>
                        <p class="lead">Comprehensive Cas protein classification and analysis results</p>
                        <p class="mb-0"><span id="resultsJobLabel" class="badge bg-info text-dark d-none"></span></p>
                        <div id="jobLinkBar" class="job-link-bar mx-auto mt-3" style="display: none;">
                            <label for="jobLinkInput" class="small fw-semibold mb-1 d-block">
                                <i class="fas fa-link me-1"></i>Job link — save it to come back to these results later
                            </label>
                            <div class="input-group input-group-sm">
                                <input type="text" class="form-control" id="jobLinkInput" readonly
                                       onclick="this.select()" aria-label="Job link">
                                <button type="button" class="btn btn-primary" id="jobLinkCopyBtn">
                                    <i class="fas fa-copy me-1"></i>Copy
                                </button>
                            </div>
                        </div>
                    </div>
                </div>
            </div>
            
            <div id="resultsContainer" style="display: none;">
                <div class="row mb-4">
                    <div class="col-lg-8">
                        <div class="card shadow">
                            <div class="card-header bg-success text-white">
                                <h5 class="mb-0"><i class="fas fa-chart-bar me-2"></i>Classification Results</h5>
                            </div>
                            <div class="card-body">
                                <div class="table-responsive">
                                    <table class="table table-hover" id="resultsTable">
                                        <thead class="table-dark">
                                            <tr>
                                                <th>Sequence ID</th>
                                                <th>Length</th>
                                                <th>Predicted Class</th>
                                                <th>Confidence</th>
                                                <th>Fold Votes</th>
                                                <th>Actions</th>
                                            </tr>
                                        </thead>
                                        <tbody>
                                            <!-- Results will be populated here -->
                                        </tbody>
                                    </table>
                                </div>
                            </div>
                        </div>
                    </div>
                    <div class="col-lg-4">
                        <div class="card shadow mb-3">
                            <div class="card-header bg-info text-dark">
                                <h6 class="mb-0"><i class="fas fa-chart-pie me-2"></i>Summary Statistics</h6>
                            </div>
                            <div class="card-body">
                                <canvas id="summaryChart" width="300" height="200"></canvas>
                            </div>
                        </div>
                        <div class="card shadow">
                            <div class="card-header bg-warning text-dark">
                                <h6 class="mb-0"><i class="fas fa-download me-2"></i>Export Options</h6>
                            </div>
                            <div class="card-body">
                                <div class="d-grid gap-2">
                                    <button class="btn btn-outline-primary btn-sm" onclick="exportResults('csv')">
                                        <i class="fas fa-file-csv me-1"></i>Export CSV
                                    </button>
                                    <button class="btn btn-outline-primary btn-sm" onclick="exportResults('json')">
                                        <i class="fas fa-file-code me-1"></i>Export JSON
                                    </button>
                                    <button class="btn btn-outline-primary btn-sm" onclick="exportResults('pdf')">
                                        <i class="fas fa-file-pdf me-1"></i>Export Report
                                    </button>
                                </div>
                            </div>
                        </div>
                    </div>
                </div>
            </div>

            <div id="processingIndicator" style="display: none;">
                <div class="text-center">
                    <div class="card shadow-lg border-0 mx-auto" style="max-width: 500px;">
                        <div class="card-body p-5">
                            <div class="spinner-border text-primary mb-3" style="width: 3rem; height: 3rem;"></div>
                            <h4>Processing Your Sequences...</h4>
                            <p id="processingJobLabel" class="mb-2 fw-semibold text-primary d-none"></p>
                            <p class="text-muted">This may take a few moments depending on the number of sequences.</p>
                            <p id="progressLabel" class="small text-muted mb-3"></p>
                            <div class="progress">
                                <div class="progress-bar progress-bar-striped progress-bar-animated" 
                                     role="progressbar" style="width: 0%" id="progressBar"></div>
                            </div>
                        </div>
                    </div>
                </div>
            </div>
        </div>
    </section>