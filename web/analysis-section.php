    <!-- Analysis Section -->
    <section id="analysis" class="section-padding bg-light">
        <div class="container">
            <div class="row">
                <div class="col-lg-8 mx-auto">
                    <div class="section-header text-center mb-5">
                        <h2 class="display-6 fw-bold">Cas Protein Prediction Interface</h2>
                        <p class="lead">Submit one protein sequence to classify it as Cas or non-Cas</p>
                    </div>
                </div>
            </div>
            
            <div class="row">
                <div class="col-lg-10 mx-auto">
                    <div class="card shadow-lg border-0">
                        <div class="card-header bg-primary text-white py-3">
                            <h4 class="mb-0"><i class="fas fa-upload me-2"></i>Sequence Input</h4>
                        </div>
                        <div class="card-body p-4">
                            <form id="analysisForm">
                                <div class="mb-4">
                                    <label class="form-label fw-bold">Input Method:</label>
                                    <div class="btn-group w-100" role="group">
                                        <input type="radio" class="btn-check" name="inputMethod" id="textInput" value="textInput" checked>
                                        <label class="btn btn-outline-primary" for="textInput">
                                            <i class="fas fa-edit me-1"></i>Text Input
                                        </label>
                                        <input type="radio" class="btn-check" name="inputMethod" id="fileInput" value="fileInput">
                                        <label class="btn btn-outline-primary" for="fileInput">
                                            <i class="fas fa-file-upload me-1"></i>File Upload
                                        </label>
                                    </div>
                                </div>

                                <div id="textInputSection">
                                    <div class="mb-3">
                                        <label for="sequenceText" class="form-label fw-bold">Protein Sequence:</label>
                                        <textarea class="form-control font-monospace" id="sequenceText" rows="8"
                                                  placeholder="Enter a single protein sequence in FASTA format (85–2000 aa):&#10;>SequenceX&#10;MKFHKQKRDEFKYFEYDKGKDMSPWKEFEAPMKPRGNLRQNSLTGDNRMSV..."></textarea>
                                        <div class="form-text">
                                            <i class="fas fa-info-circle me-1"></i>
                                            One sequence per submission. Allowed length: <strong>85–2000 amino acids</strong>.
                                        </div>
                                    </div>
                                    <div class="row">
                                        <div class="col-md-6">
                                            <div class="input-group mb-3">
                                                <span class="input-group-text"><i class="fas fa-hashtag"></i></span>
                                                <input type="text" class="form-control" placeholder="Job Name (Optional)" id="jobName" name="jobName" maxlength="120">
                                            </div>
                                        </div>
                                        <div class="col-md-6">
                                            <div class="input-group mb-1">
                                                <span class="input-group-text"><i class="fas fa-envelope"></i></span>
                                                <input type="email" class="form-control" placeholder="Email (optional, for a completion notice)" id="email" name="email" maxlength="254" autocomplete="email">
                                            </div>
                                            <div class="form-text text-muted small mb-3">
                                                <i class="fas fa-info-circle me-1"></i>
                                                No e-mail after completion? Use the job link shown after submission (or bookmark this page) to see the results.
                                            </div>
                                        </div>
                                    </div>
                                </div>

                                <div id="fileInputSection" style="display: none;">
                                    <div class="mb-3">
                                        <label for="sequenceFile" class="form-label fw-bold">Upload FASTA File:</label>
                                        <input class="form-control" type="file" id="sequenceFile" accept=".fasta,.fa,.txt">
                                        <div class="form-text">
                                            Supported formats: FASTA (.fasta, .fa, .txt).
                                            <strong>One sequence per file, 85–2000 aa; max file size 10 KB.</strong>
                                        </div>
                                    </div>
                                </div>

                                <div class="d-flex flex-column flex-sm-row justify-content-center gap-2 gap-sm-3">
                                    <button type="submit" class="btn btn-primary btn-lg px-5">
                                        <i class="fas fa-play me-2"></i>Predict
                                    </button>
                                    <button type="button" class="btn btn-outline-secondary btn-lg px-4" id="exampleBtn">
                                        <i class="fas fa-clipboard-list me-2"></i>Load Example
                                    </button>
                                </div>
                            </form>
                        </div>
                    </div>
                </div>
            </div>
        </div>
    </section>