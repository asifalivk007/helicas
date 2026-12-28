    <!-- Hero Section -->
    <section id="home" class="hero-section">
        <style>
            /* ── "How it works" card (right column of the hero) ─────────────── */
            .cas-flow {
                border-radius: 1rem;
                background: #fff;
                border: 1px solid rgba(19, 42, 19, 0.08);
                box-shadow: 0 18px 40px -22px rgba(19, 42, 19, 0.45);
                text-align: left;
            }
            .cas-flow__title {
                font-size: 0.78rem; letter-spacing: 0.08em; text-transform: uppercase;
                font-weight: 700; color: var(--secondary-color);
            }
            .cas-flow__steps { list-style: none; margin: 0; padding: 0; position: relative; }
            /* the vertical line joining the step numbers */
            .cas-flow__steps::before {
                content: ""; position: absolute; left: 19px; top: 22px; bottom: 22px;
                width: 2px; background: linear-gradient(var(--primary-color), var(--success-color));
                opacity: 0.35;
            }
            .cas-flow__step {
                display: flex; gap: 0.9rem; align-items: flex-start; position: relative;
                padding: 0.55rem 0;
                opacity: 0; transform: translateY(8px);
                animation: casFlowIn 450ms ease-out forwards; animation-delay: var(--delay, 0ms);
            }
            .cas-flow__num {
                flex: 0 0 40px; height: 40px; border-radius: 50%;
                display: inline-flex; align-items: center; justify-content: center;
                background: var(--primary-color); color: #fff; font-weight: 700;
                box-shadow: 0 0 0 4px #fff;
            }
            .cas-flow__step:last-child .cas-flow__num { background: var(--dark-color); }
            .cas-flow__head { font-weight: 600; color: var(--dark-color); line-height: 1.25; }
            .cas-flow__head i { color: var(--primary-color); margin-left: 0.35rem; font-size: 0.85em; }
            .cas-flow__text { font-size: 0.84rem; color: #5b6b57; line-height: 1.4; margin-top: 0.15rem; }
            .cas-flow__stats {
                display: grid; grid-template-columns: repeat(3, 1fr); gap: 0.6rem;
                border-top: 1px solid rgba(19, 42, 19, 0.08); padding-top: 1rem; margin-top: 0.75rem;
            }
            .cas-flow__stat {
                background: var(--light-color); border-radius: 0.6rem; padding: 0.6rem 0.5rem; text-align: center;
            }
            .cas-flow__value { font-size: 1.45rem; font-weight: 700; color: var(--secondary-color); line-height: 1.1; }
            .cas-flow__label { font-size: 0.72rem; color: #4a5a46; line-height: 1.25; margin-top: 0.2rem; }
            @keyframes casFlowIn { to { opacity: 1; transform: none; } }
            @media (max-width: 400px) {
                .cas-flow__stats { grid-template-columns: 1fr; }
            }
            @media (prefers-reduced-motion: reduce) {
                .cas-flow__step { animation: none; opacity: 1; transform: none; }
            }
        </style>
        <div class="container">
            <div class="row align-items-center min-vh-100 g-5">
                <div class="col-lg-6">
                    <div class="hero-content">
                        <h1 class="display-4 fw-bold mb-4">
                            <span class="text-primary">HELI-Cas</span>
                        </h1>
                        <p class="text-muted mb-3" style="font-size: 1.575rem;">
                            <strong><span class="text-primary">H</span>igh-dimensional <span class="text-primary">E</span>nsemble <span class="text-primary">L</span>earning for <span class="text-primary">I</span>dentification of <span class="text-primary">Cas</span> proteins</strong>
                        </p>
                        <p class="lead mb-4">
                            A binary machine-learning classifier that predicts whether a single protein sequence is a CRISPR-associated (Cas) protein — using a multi-modal feature pipeline and a 5-fold CatBoost ensemble.
                        </p>
                        <div class="feature-highlights mb-4">
                            <div class="row g-3">
                                <div class="col-md-6">
                                    <div class="feature-item">
                                        <i class="fas fa-dna text-primary me-2"></i>
                                        <span>Binary: Cas vs Non-Cas</span>
                                    </div>
                                </div>
                                <div class="col-md-6">
                                    <div class="feature-item">
                                        <i class="fas fa-layer-group text-primary me-2"></i>
                                        <span>5-fold CatBoost ensemble</span>
                                    </div>
                                </div>
                                <div class="col-md-6">
                                    <div class="feature-item">
                                        <i class="fas fa-puzzle-piece text-primary me-2"></i>
                                        <span>PSSM · HMM · physicochemical features</span>
                                    </div>
                                </div>
                                <div class="col-md-6">
                                    <div class="feature-item">
                                        <i class="fas fa-file-export text-primary me-2"></i>
                                        <span>Export CSV · JSON · PDF</span>
                                    </div>
                                </div>
                            </div>
                        </div>
                        <div class="hero-buttons">
                            <a href="analysis.php" class="btn btn-primary btn-lg me-3">
                                <i class="fas fa-play me-2"></i>Start Analysis
                            </a>
                            <a href="documentation.php" class="btn btn-outline-primary btn-lg">
                                <i class="fas fa-book me-2"></i>Documentation
                            </a>
                        </div>
                    </div>
                </div>

                <div class="col-lg-6">
                    <div class="hero-visual">
                        <div class="card cas-flow p-4">
                            <div class="cas-flow__title mb-3"><i class="fas fa-diagram-project me-1"></i> How it works</div>
                            <ol class="cas-flow__steps">
                                <li class="cas-flow__step" style="--delay:0ms;">
                                    <span class="cas-flow__num">1</span>
                                    <div>
                                        <div class="cas-flow__head">One protein sequence<i class="fas fa-dna"></i></div>
                                        <div class="cas-flow__text">FASTA, 85–2,000 residues; batch files are split into one job per sequence.</div>
                                    </div>
                                </li>
                                <li class="cas-flow__step" style="--delay:120ms;">
                                    <span class="cas-flow__num">2</span>
                                    <div>
                                        <div class="cas-flow__head">75,208 features<i class="fas fa-layer-group"></i></div>
                                        <div class="cas-flow__text">Sequence composition and order, PSI-BLAST profiles, predicted structure and disorder, Pfam/PGAP HMM hits and phmmer similarity to known Cas proteins.</div>
                                    </div>
                                </li>
                                <li class="cas-flow__step" style="--delay:240ms;">
                                    <span class="cas-flow__num">3</span>
                                    <div>
                                        <div class="cas-flow__head">36–55 features per model<i class="fas fa-filter"></i></div>
                                        <div class="cas-flow__text">Chosen inside each cross-validation fold by two ANOVA → mRMR → Boruta pipelines, on training proteins only.</div>
                                    </div>
                                </li>
                                <li class="cas-flow__step" style="--delay:360ms;">
                                    <span class="cas-flow__num">4</span>
                                    <div>
                                        <div class="cas-flow__head">Five CatBoost models vote<i class="fas fa-check-to-slot"></i></div>
                                        <div class="cas-flow__text">Cas if at least 3 of 5 vote Cas; you get the call, the mean probability and the fold agreement (0–5).</div>
                                    </div>
                                </li>
                            </ol>
                            <div class="cas-flow__stats">
                                <div class="cas-flow__stat">
                                    <div class="cas-flow__value">0.953</div>
                                    <div class="cas-flow__label">MCC on independent sets D1 and D2</div>
                                </div>
                                <div class="cas-flow__stat">
                                    <div class="cas-flow__value">0.976</div>
                                    <div class="cas-flow__label">Accuracy on independent sets D1 and D2</div>
                                </div>
                                <div class="cas-flow__stat">
                                    <div class="cas-flow__value">0</div>
                                    <div class="cas-flow__label">Cas proteins missed in D1 and D2</div>
                                </div>
                            </div>
                        </div>
                    </div>
                </div>
            </div>
        </div>
    </section>