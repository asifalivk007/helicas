    <!-- About Section -->
    <section id="about" class="section-padding">
        <div class="container">
            <div class="row">
                <div class="col-lg-8 mx-auto">
                    <div class="section-header text-center mb-5">
                        <img src="images/helicas.png" alt="HELI-Cas Logo"
                             style="height:140px;width:auto;background:transparent;margin-bottom:1rem;">
                        <h2 class="display-5 fw-bold">About HELI-Cas</h2>
                        <p class="lead">A binary classifier that identifies whether a single input protein sequence is a CRISPR-associated (Cas) protein or not.</p>
                    </div>
                </div>
            </div>

            <div class="row">
                <div class="col-lg-6 mb-4">
                    <div class="card h-100 shadow border-0">
                        <div class="card-body p-4">
                            <div class="text-primary mb-3">
                                <i class="fas fa-bullseye fa-2x"></i>
                            </div>
                            <h4 class="fw-bold mb-3">What it does</h4>
                            <p class="mb-0">HELI-Cas accepts <strong>one protein sequence</strong> (85–2000 aa) in FASTA format and returns a <strong>Cas / Non-Cas</strong> prediction with an averaged confidence score and a per-fold vote count. It is intended as a first-pass screen for candidate Cas proteins in hypothetical protein sets or newly assembled genomes, <em>not</em> as a Cas <em>type</em> or <em>subtype</em> (Type I–VI, Class 1/2) caller — subtyping is out of scope.</p>
                        </div>
                    </div>
                </div>
                <div class="col-lg-6 mb-4">
                    <div class="card h-100 shadow border-0">
                        <div class="card-body p-4">
                            <div class="text-success mb-3">
                                <i class="fas fa-cogs fa-2x"></i>
                            </div>
                            <h4 class="fw-bold mb-3">How it works</h4>
                            <p class="mb-0">A fixed pipeline extracts multi-modal features — ProFeatX / iFeature descriptors, BioPython physicochemical indices, PSI-BLAST PSSM profiles (UniRef50), SpineX torsion angles and solvent accessibility, flDPnn disorder, pyhmmer scans against Pfam-A and PGAP/TIGRFAMs, and phmmer similarity to known Cas proteins — and scores each sequence with a <strong>5-fold ensemble</strong> of CatBoost classifiers, each using its own features selected during training (<strong>109</strong> in total, plus 2 phmmer scores). The final label is decided by majority vote (≥ 3/5 folds → Cas); the reported probability is the mean of the five fold probabilities. See the Documentation page for full pipeline details.</p>
                        </div>
                    </div>
                </div>
            </div>

            <div class="row">
                <div class="col-md-4 mb-4">
                    <div class="card h-100 border-0 bg-light">
                        <div class="card-body p-4 text-center">
                            <div class="text-primary mb-2"><i class="fas fa-sign-in-alt fa-lg"></i></div>
                            <h6 class="fw-bold">Input</h6>
                            <p class="mb-0 small text-muted">1 FASTA record, 85–2000 amino acids. Max file size 10 KB.</p>
                        </div>
                    </div>
                </div>
                <div class="col-md-4 mb-4">
                    <div class="card h-100 border-0 bg-light">
                        <div class="card-body p-4 text-center">
                            <div class="text-success mb-2"><i class="fas fa-sign-out-alt fa-lg"></i></div>
                            <h6 class="fw-bold">Output</h6>
                            <p class="mb-0 small text-muted">Cas / Non-Cas label, mean probability, fold-vote count (0–5). Exportable as CSV, JSON, or PDF.</p>
                        </div>
                    </div>
                </div>
                <div class="col-md-4 mb-4">
                    <div class="card h-100 border-0 bg-light">
                        <div class="card-body p-4 text-center">
                            <div class="text-warning mb-2"><i class="fas fa-stopwatch fa-lg"></i></div>
                            <h6 class="fw-bold">Runtime</h6>
                            <p class="mb-0 small text-muted">Typically 3–6 minutes; a short protein (~100 aa) can finish in 2–3. Proteins near the 2,000 aa ceiling take substantially longer, mostly in PSI-BLAST and flDPnn. Jobs queue when the server is busy; time limit 2 hours.</p>
                        </div>
                    </div>
                </div>
            </div>

            <div class="row">
                <div class="col-lg-8 mx-auto">
                    <div class="card shadow-lg border-0">
                        <div class="card-body p-5">
                            <h4 class="fw-bold text-center mb-4">Publication & Citation</h4>
                            <div class="citation-box bg-light p-4 rounded">
                                <p class="mb-2"><strong>HELI-Cas: a multi-source feature ensemble learning framework for accurate identification of CRISPR-associated proteins</strong></p>
                                <p class="text-muted mb-2">A.A. Vadakkethil, A.M. Hosamani, U.B. Angadi, K.A. Molla, S. Jaiswal, M.A. Iquebal</p>
                                <p class="text-muted mb-3">Manuscript in preparation. Until it is published, please cite the web server:</p>
                                <p class="small mb-3" id="heliCitation" style="font-family: var(--bs-font-monospace); background: #fff; padding: 0.75rem; border-radius: 0.4rem;">Vadakkethil AA, Hosamani AM, Angadi UB, Molla KA, Jaiswal S, Iquebal MA. HELI-Cas: identification of CRISPR-associated proteins. Web server, https://heli-cas.abrl.in/ (accessed <?= date("j F Y") ?>).</p>
                                <div class="text-center">
                                    <button type="button" class="btn btn-outline-primary" id="copyCitationBtn">
                                        <i class="fas fa-copy me-1"></i>Copy citation
                                    </button>
                                </div>
                            </div>
                            <script <?= $nonceAttr ?>>
                                document.getElementById('copyCitationBtn').addEventListener('click', function () {
                                    const text = document.getElementById('heliCitation').innerText.trim();
                                    const done = () => { this.innerHTML = '<i class="fas fa-check me-1"></i>Copied'; };
                                    if (navigator.clipboard) { navigator.clipboard.writeText(text).then(done); }
                                    else { const r = document.createRange(); r.selectNodeContents(document.getElementById('heliCitation'));
                                           const s = getSelection(); s.removeAllRanges(); s.addRange(r); document.execCommand('copy'); done(); }
                                });
                            </script>
                        </div>
                    </div>
                </div>
            </div>
        </div>
    </section>