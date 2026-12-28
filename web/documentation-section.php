    <!-- Documentation Section -->
    <section id="documentation" class="section-padding bg-light">
        <div class="container">
            <div class="row">
                <div class="col-lg-8 mx-auto">
                    <div class="section-header text-center mb-5">
                        <h2 class="display-5 fw-bold">Documentation</h2>
                        <p class="lead">How HELI-Cas works and how to use it — API, pipeline, and result interpretation.</p>
                    </div>
                </div>
            </div>

            <div class="row">
                <div class="col-lg-3">
                    <div class="list-group" id="documentation-nav">
                        <a class="list-group-item list-group-item-action active" data-bs-toggle="list" href="#overview">
                            <i class="fas fa-home me-2"></i>Overview
                        </a>
                        <a class="list-group-item list-group-item-action" data-bs-toggle="list" href="#getting-started">
                            <i class="fas fa-play me-2"></i>Getting Started
                        </a>
                        <a class="list-group-item list-group-item-action" data-bs-toggle="list" href="#input-formats">
                            <i class="fas fa-file-alt me-2"></i>Input Formats
                        </a>
                        <a class="list-group-item list-group-item-action" data-bs-toggle="list" href="#parameters">
                            <i class="fas fa-flask me-2"></i>Pipeline Stages
                        </a>
                        <a class="list-group-item list-group-item-action" data-bs-toggle="list" href="#interpreting-results">
                            <i class="fas fa-chart-line me-2"></i>Interpreting Results
                        </a>
                    </div>
                </div>
                <div class="col-lg-9">
                    <div class="tab-content">

                        <!-- ── Overview ──────────────────────────────────────── -->
                        <div class="tab-pane fade show active" id="overview">
                            <div class="card shadow border-0">
                                <div class="card-body p-4">
                                    <h3 class="fw-bold mb-3">Overview</h3>
                                    <p>HELI-Cas is a web service that predicts whether a protein sequence is a <strong>Cas</strong> (CRISPR-associated) protein or <strong>Non-Cas</strong>. It combines profile-based homology, structural descriptors, and physicochemical features with an ensemble of five CatBoost classifiers, one per cross-validation fold, for a binary Cas / Non-Cas classification.</p>

                                    <h5 class="fw-bold mt-4 mb-3">At a glance</h5>
                                    <ul class="list-unstyled">
                                        <li class="mb-2"><i class="fas fa-check-circle text-success me-2"></i>Binary classifier: <strong>Cas</strong> vs. <strong>Non-Cas</strong></li>
                                        <li class="mb-2"><i class="fas fa-check-circle text-success me-2"></i>5-fold ensemble: one CatBoost classifier per fold, each with its own selected features and threshold</li>
                                        <li class="mb-2"><i class="fas fa-check-circle text-success me-2"></i>109 features selected by dual-pipeline mRMR–Boruta inside each fold, plus 2 phmmer similarity scores, spanning sequence, evolutionary-profile, structure/disorder, physicochemical and HMM signals</li>
                                        <li class="mb-2"><i class="fas fa-check-circle text-success me-2"></i>Cross-validation macro-F1 <strong>0.948&nbsp;±&nbsp;0.025</strong>, MCC <strong>0.897&nbsp;±&nbsp;0.051</strong> (5-fold CV); independent benchmarks MCC <strong>0.953</strong> on D1 (N&nbsp;=&nbsp;206) and <strong>0.953</strong> on D2 (N&nbsp;=&nbsp;126)</li>
                                        <li class="mb-2"><i class="fas fa-check-circle text-success me-2"></i>Asynchronous job API with FASTA upload and JSON body support</li>
                                        <li class="mb-2"><i class="fas fa-check-circle text-success me-2"></i>Batch Analysis page: upload a multi-sequence FASTA and it is split into one job per sequence, each scored independently</li>
                                    </ul>

                                    <div class="alert alert-info mt-4 mb-0">
                                        <i class="fas fa-info-circle me-2"></i>
                                        <strong>Scope:</strong> The model distinguishes Cas from Non-Cas proteins. It does <em>not</em> assign a Cas subtype (e.g., Cas9 vs. Cas12 vs. Cas13). For type or subtype assignment, run the predicted Cas proteins through a dedicated CRISPR-Cas typing tool or an HMM search against Cas family profiles.
                                    </div>
                                </div>
                            </div>
                        </div>

                        <!-- ── Getting Started ───────────────────────────────── -->
                        <div class="tab-pane fade" id="getting-started">
                            <div class="card shadow border-0">
                                <div class="card-body p-4">
                                    <h3 class="fw-bold mb-3">Getting Started</h3>
                                    <div class="row g-4">
                                        <div class="col-md-6">
                                            <h5 class="fw-bold"><i class="fas fa-edit text-primary me-2"></i>Step 1 — Prepare a FASTA</h5>
                                            <p class="mb-0">Put one or more protein sequences in standard FASTA. Each entry must begin with a <code>&gt;</code> header line that carries a unique identifier, followed by one or more lines of single-letter amino acids.</p>
                                        </div>
                                        <div class="col-md-6">
                                            <h5 class="fw-bold"><i class="fas fa-upload text-primary me-2"></i>Step 2 — Submit</h5>
                                            <p class="mb-0">On the <a href="analysis.php">Analysis</a> page, either paste the FASTA into the text box or upload a <code>.fasta</code> / <code>.fa</code> / <code>.txt</code> file and press <strong>Predict</strong>. The API returns a <code>job_id</code> immediately.</p>
                                        </div>
                                        <div class="col-md-6">
                                            <h5 class="fw-bold"><i class="fas fa-clock text-primary me-2"></i>Step 3 — Wait for processing</h5>
                                            <p class="mb-0">The pipeline runs BLAST-based PSSM generation, SpineX, ProFeatX, iFeature, flDPnn, and HMM scans under the hood. The front-end polls <code>/api/status/{job_id}</code> until the job reports <code>completed</code>.</p>
                                        </div>
                                        <div class="col-md-6">
                                            <h5 class="fw-bold"><i class="fas fa-chart-bar text-primary me-2"></i>Step 4 — Read the results</h5>
                                            <p class="mb-0">Each sequence gets a <strong>label</strong> (Cas/Non-Cas), a <strong>probability</strong> averaged across folds, and a <strong>fold-vote count</strong> (0–5). Export as CSV, JSON, or a PDF report from the results panel. Each job has its own link (<code>view-job.php?job_id=…</code>) that you can save or share. Results stay on the server for <strong>30 days</strong> after a job finishes and are then deleted, so download an export if you need them for longer.</p>
                                        </div>
                                    </div>

                                    <div class="alert alert-warning mt-4 mb-0">
                                        <i class="fas fa-exclamation-triangle me-2"></i>
                                        Each submission accepts <strong>a single protein sequence, 85–2000 amino acids long</strong>. Most sequences finish in 3–6 minutes on CPU, and a short protein (~100 aa) can finish in 2–3; sequences near the 2000 aa ceiling take substantially longer, mostly in PSI-BLAST and flDPnn. The job worker has a 2-hour timeout.
                                    </div>
                                </div>
                            </div>
                        </div>

                        <!-- ── Input Formats ─────────────────────────────────── -->
                        <div class="tab-pane fade" id="input-formats">
                            <div class="card shadow border-0">
                                <div class="card-body p-4">
                                    <h3 class="fw-bold mb-3">Input Formats</h3>

                                    <h5 class="fw-bold">FASTA</h5>
                                    <p>Standard FASTA with single-letter amino-acid sequences. <strong>Exactly one entry per submission.</strong> Sequence length must be between 85 and 2000 amino acids (inclusive).</p>
                                    <div class="bg-light p-3 border rounded font-monospace mb-4" style="white-space: pre-wrap; font-size: 0.85rem;">&gt;sp|Q99ZW2|CAS9_STRP1 CRISPR-associated endonuclease Cas9/Csn1
MDKKYSIGLDIGTNSVGWAVITDEYKVPSKKFKVLGNTDRHSIKKNLIGALLFDSGETAEAT
RLKRTARRRYTRRKNRICYLQEIFSNEMAKVDDSFFHRLEESFLVEEDKKHERHPIFGNIVD
...
&gt;sp|D3E4V5|CAS2_METRM CRISPR-associated endoribonuclease Cas2
MRILVAYDISTDDKRRKVAKVLESYGQRVQYSVFECTLSTSQMNKLILELEQIIDPDEDSI
RIYKLCENCSKVVVTTIGEPTKGIEFLGRGKSKEKKMELV</div>

                                    <h5 class="fw-bold">Accepted uploads</h5>
                                    <ul>
                                        <li><strong>Extensions:</strong> <code>.fasta</code>, <code>.fa</code>, <code>.txt</code></li>
                                        <li><strong>Maximum file size:</strong> 10 KB per submission (enough for one ≤ 2000 aa sequence plus header and whitespace)</li>
                                        <li><strong>Sequences per submission:</strong> exactly 1</li>
                                        <li><strong>Sequence length:</strong> 85–2000 amino acids (inclusive)</li>
                                        <li><strong>Validation:</strong> the input must be non-empty, begin with a <code>&gt;</code> header, and satisfy the length + count limits above</li>
                                        <li><strong>Encoding:</strong> UTF-8; bytes that cannot be decoded are replaced, so plain ASCII FASTA is safest</li>
                                    </ul>

                                    <h5 class="fw-bold mt-4">Sequence notes</h5>
                                    <ul class="mb-0">
                                        <li>Use the 20 canonical amino-acid letters. Ambiguity codes (<code>B</code>, <code>J</code>, <code>O</code>, <code>U</code>, <code>X</code>, <code>Z</code>) are accepted but feature extractors may handle them conservatively.</li>
                                        <li>PSI-BLAST dominates per-sequence runtime, so trimming very long sequences or removing obvious non-protein noise (e.g., leading DNA) can help throughput.</li>
                                        <li>Sequence identifiers appearing in the results correspond to the first whitespace-delimited token of each FASTA header.</li>
                                    </ul>
                                </div>
                            </div>
                        </div>

                        <!-- ── Pipeline Stages (was: Parameters) ─────────────── -->
                        <div class="tab-pane fade" id="parameters">
                            <div class="card shadow border-0">
                                <div class="card-body p-4">
                                    <h3 class="fw-bold mb-3">Pipeline Stages</h3>
                                    <p class="text-muted">No tunable parameters are exposed in the public UI — the pipeline runs a fixed, curated feature set designed for accuracy. For reference, these are the stages that execute for every submitted job.</p>

                                    <div class="row g-4 mt-2">
                                        <div class="col-md-6">
                                            <h5 class="fw-bold text-primary"><i class="fas fa-dna me-2"></i>1. Feature extraction</h5>
                                            <p class="mb-0">The 22 ProFeatX / iFeature descriptor modules the model uses run inside the tools container, with the same extraction program that computed the training features. PSI-BLAST against UniRef50 (3 iterations) produces PSSM profiles; SpineX predicts backbone torsion angles and solvent accessibility; flDPnn (via <code>fldpnn.sif</code>) adds disorder features. Position-specific encodings use the first 85 residues.</p>
                                        </div>
                                        <div class="col-md-6">
                                            <h5 class="fw-bold text-success"><i class="fas fa-atom me-2"></i>2. Physicochemical features</h5>
                                            <p class="mb-0">BioPython's <code>ProteinAnalysis</code> contributes 14 <code>physico_*</code> features — molecular weight, isoelectric point, GRAVY, instability and aromaticity indices, secondary-structure fractions, and net charge at pH 7.</p>
                                        </div>
                                        <div class="col-md-6">
                                            <h5 class="fw-bold text-warning"><i class="fas fa-project-diagram me-2"></i>3. HMM evidence</h5>
                                            <p class="mb-0">pyhmmer 0.12 scans each sequence against Pfam-A and PGAP/TIGRFAMs. E-values are computed on the training database scale. The model uses the Cas-specificity score, log&#8321;&#8320; of the best Cas-family E-value and the total number of hits. phmmer adds two similarity scores to the Cas proteins each fold model was trained on.</p>
                                        </div>
                                        <div class="col-md-6">
                                            <h5 class="fw-bold text-info"><i class="fas fa-filter me-2"></i>4. Feature selection</h5>
                                            <p class="mb-0">Selection happened during training, inside each cross-validation fold: ANOVA, mRMR and Boruta in two pipelines (global and per feature block). The 109 features used by the five fold models are computed for each query; each fold model reads its own 36–55.</p>
                                        </div>
                                        <div class="col-md-12">
                                            <h5 class="fw-bold text-secondary"><i class="fas fa-layer-group me-2"></i>5. Prediction</h5>
                                            <p class="mb-0">Five fold models (<code>fold_0.joblib</code> … <code>fold_4.joblib</code>, one CatBoost classifier each) are loaded and scored. Each fold applies its own decision threshold, chosen by inner cross-validation on its training data; the final label is decided by <strong>majority vote</strong> (≥ 3/5 folds → Cas). The reported probability is the mean of the five fold probabilities.</p>
                                        </div>
                                    </div>
                                </div>
                            </div>
                        </div>

                        <!-- ── Interpreting Results ──────────────────────────── -->
                        <div class="tab-pane fade" id="interpreting-results">
                            <div class="card shadow border-0">
                                <div class="card-body p-4">
                                    <h3 class="fw-bold mb-3">Interpreting Results</h3>

                                    <h5 class="fw-bold text-primary">Per-sequence output fields</h5>
                                    <div class="table-responsive">
                                        <table class="table table-sm align-middle">
                                            <thead>
                                                <tr>
                                                    <th>Field</th>
                                                    <th>Type</th>
                                                    <th>Meaning</th>
                                                </tr>
                                            </thead>
                                            <tbody>
                                                <tr>
                                                    <td><code>sequence_id</code></td>
                                                    <td>string</td>
                                                    <td>The first token of the FASTA header line for this sequence.</td>
                                                </tr>
                                                <tr>
                                                    <td><code>prediction</code></td>
                                                    <td>"Cas" | "Non-Cas"</td>
                                                    <td>Final label from majority vote across the five folds.</td>
                                                </tr>
                                                <tr>
                                                    <td><code>probability</code></td>
                                                    <td>float ∈ [0, 1]</td>
                                                    <td>Mean of the five per-fold probabilities. Not a calibrated confidence per se, but monotonic with ensemble agreement.</td>
                                                </tr>
                                                <tr>
                                                    <td><code>fold_votes</code></td>
                                                    <td>integer 0–5</td>
                                                    <td>Number of folds that individually called the sequence Cas at their per-fold threshold. ≥ 3 ⇒ <code>prediction = "Cas"</code>.</td>
                                                </tr>
                                            </tbody>
                                        </table>
                                    </div>

                                    <h5 class="fw-bold text-success mt-4">Reading the fold vote</h5>
                                    <div class="row g-3 mb-3">
                                        <div class="col-md-4">
                                            <div class="badge bg-success p-2 w-100">Strong Cas (5/5)</div>
                                            <small class="text-muted d-block mt-1">All folds agree — highest confidence.</small>
                                        </div>
                                        <div class="col-md-4">
                                            <div class="badge bg-warning p-2 w-100" style="color: var(--dark-color);">Borderline (3–4 / 5)</div>
                                            <small class="text-muted d-block mt-1">Majority Cas but some disagreement — worth cross-checking, e.g. with a Pfam/HMMER search. On the independent test sets, every false positive had a mean probability of at most 0.66.</small>
                                        </div>
                                        <div class="col-md-4">
                                            <div class="badge bg-secondary p-2 w-100">Non-Cas (0–2 / 5)</div>
                                            <small class="text-muted d-block mt-1">Minority or no folds called Cas — classified Non-Cas.</small>
                                        </div>
                                    </div>

                                    <h5 class="fw-bold mt-4">Job summary counters</h5>
                                    <p class="mb-0">On job completion the API also returns <code>n_sequences</code>, <code>n_cas</code>, and <code>n_noncas</code>, mirroring the aggregate counts shown in the results panel.</p>
                                </div>
                            </div>
                        </div>

                    </div>
                </div>
            </div>
        </div>
    </section>
