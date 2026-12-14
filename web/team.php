<?php include 'header.php'; ?>

<style>
    /* Team page — reuses the site's Bootstrap card pattern. The only
       local classes are .team-member (hover lift), .team-member__avatar
       (engraved-ring circular avatar, same idiom as .cas-workflow__circle
       in hero-section.php), and a re-scoped .social-btn. */

    .team-member {
        transition: transform 220ms ease, box-shadow 220ms ease;
    }
    .team-member:hover {
        transform: translateY(-5px);
        box-shadow: 0 12px 28px rgba(19, 42, 19, 0.12) !important;
    }

    .team-member__avatar {
        width: 160px;
        height: 160px;
        border-radius: 50%;
        padding: 6px;
        background: radial-gradient(circle at 30% 30%,
                                    rgba(79, 119, 45, 0.22) 0%,
                                    rgba(49, 87, 44, 0.08) 70%);
        box-shadow: inset 0 0 0 1px rgba(0, 0, 0, 0.05);
        transition: box-shadow 220ms ease;
    }
    .team-member:hover .team-member__avatar {
        box-shadow: inset 0 0 0 1px rgba(0, 0, 0, 0.06),
                    0 0 0 4px rgba(144, 169, 85, 0.28);
    }
    .team-member__photo {
        width: 100%;
        height: 100%;
        border-radius: 50%;
        object-fit: cover;
        display: block;
    }
    .team-member__photo.team-member__initials {
        display: flex;
        align-items: center;
        justify-content: center;
        background: var(--primary-color);
        color: #fff;
        font-size: 2.6rem;
        font-weight: 700;
        letter-spacing: 0.04em;
    }

    .social-btn {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        width: 36px;
        height: 36px;
        border-radius: 50%;
        background: var(--info-color);
        color: var(--dark-color);
        text-decoration: none;
        transition: transform 180ms ease,
                    background-color 180ms ease,
                    color 180ms ease;
    }
    .social-btn:hover,
    .social-btn:focus-visible {
        background: var(--primary-color);
        color: #fff;
        transform: translateY(-2px);
    }

    @media (prefers-reduced-motion: reduce) {
        .team-member,
        .team-member__avatar,
        .social-btn {
            transition: none;
        }
        .team-member:hover { transform: none; }
    }
</style>

<!-- Team Section -->
<section id="team" class="section active">
    <div class="section-padding bg-light">
        <div class="container">
            <div class="section-header text-center mb-5">
                <h2 class="display-5 fw-bold">The Team</h2>
                <p class="lead mb-0">Researchers and collaborators behind HELI-Cas.</p>
            </div>

            <!-- First Row - 4 Members -->
            <div class="row row-cols-1 row-cols-md-2 row-cols-xl-4 g-4 mb-4">
                <div class="col">
                    <div class="card h-100 border-0 shadow team-member">
                        <div class="card-body text-center p-4">
                            <div class="team-member__avatar mx-auto mb-3">
                                <img class="team-member__photo" src="images/team/asif_500.png" alt="Asif Ali Vadakkethil">
                            </div>
                            <h5 class="fw-semibold mb-1">Asif Ali Vadakkethil</h5>
                            <div class="text-primary fw-semibold small text-uppercase mb-2" style="letter-spacing:0.06em;">PhD Research Scholar</div>
                            <div class="small text-muted mb-1">Agricultural Bioinformatics Division</div>
                            <div class="small text-muted fst-italic mb-3">ICAR-IASRI, New Delhi</div>
                            <div class="d-flex justify-content-center gap-2">
                                <a class="social-btn" href="https://orcid.org/0009-0007-4711-9200" target="_blank" aria-label="ORCID profile">
                                    <i class="fas fa-address-card"></i>
                                </a>
                                <a class="social-btn" href="https://www.linkedin.com/in/asif-ali-v-k-18b614136/" target="_blank" aria-label="LinkedIn profile">
                                    <i class="fab fa-linkedin-in"></i>
                                </a>
                            </div>
                        </div>
                    </div>
                </div>

                <div class="col">
                    <div class="card h-100 border-0 shadow team-member">
                        <div class="card-body text-center p-4">
                            <div class="team-member__avatar mx-auto mb-3">
                                <img class="team-member__photo" src="images/team/mir_500.png" alt="Dr. Mir Asif Iquebal">
                            </div>
                            <h5 class="fw-semibold mb-1">Dr. Mir Asif Iquebal</h5>
                            <div class="text-primary fw-semibold small text-uppercase mb-2" style="letter-spacing:0.06em;">Principal Scientist</div>
                            <div class="small text-muted mb-1">Agricultural Bioinformatics Division</div>
                            <div class="small text-muted fst-italic mb-3">ICAR-IASRI, New Delhi</div>
                            <div class="d-flex justify-content-center gap-2">
                                <a class="social-btn" href="https://iasri-old.icar.gov.in/ma-iquebal/" target="_blank" aria-label="Institute profile">
                                    <i class="fas fa-address-card"></i>
                                </a>
                                <a class="social-btn" href="https://www.linkedin.com/in/mir-asif-iquebal-9b885812/?originalSubdomain=in" target="_blank" aria-label="LinkedIn profile">
                                    <i class="fab fa-linkedin-in"></i>
                                </a>
                            </div>
                        </div>
                    </div>
                </div>

                <div class="col">
                    <div class="card h-100 border-0 shadow team-member">
                        <div class="card-body text-center p-4">
                            <div class="team-member__avatar mx-auto mb-3">
                                <img class="team-member__photo" src="images/team/sarika_500.png" alt="Dr. Sarika">
                            </div>
                            <h5 class="fw-semibold mb-1">Dr. Sarika</h5>
                            <div class="text-primary fw-semibold small text-uppercase mb-2" style="letter-spacing:0.06em;">Principal Scientist</div>
                            <div class="small text-muted mb-1">Agricultural Bioinformatics Division</div>
                            <div class="small text-muted fst-italic mb-3">ICAR-IASRI, New Delhi</div>
                            <div class="d-flex justify-content-center gap-2">
                                <a class="social-btn" href="https://iasri-old.icar.gov.in/sarika/" target="_blank" aria-label="Institute profile">
                                    <i class="fas fa-address-card"></i>
                                </a>
                                <a class="social-btn" href="https://www.linkedin.com/in/sarika-jaiswal-2291a4b/?originalSubdomain=in" target="_blank" aria-label="LinkedIn profile">
                                    <i class="fab fa-linkedin-in"></i>
                                </a>
                            </div>
                        </div>
                    </div>
                </div>

                <div class="col">
                    <div class="card h-100 border-0 shadow team-member">
                        <div class="card-body text-center p-4">
                            <div class="team-member__avatar mx-auto mb-3">
                                <img class="team-member__photo" src="images/team/kutub_500.png" alt="Dr. Kutubuddin Ali Molla">
                            </div>
                            <h5 class="fw-semibold mb-1">Dr. Kutubuddin Ali Molla</h5>
                            <div class="text-primary fw-semibold small text-uppercase mb-2" style="letter-spacing:0.06em;">Senior Scientist</div>
                            <div class="small text-muted mb-1">Crop Improvement Division</div>
                            <div class="small text-muted fst-italic mb-3">ICAR-CRRI, Cuttack</div>
                            <div class="d-flex justify-content-center gap-2">
                                <a class="social-btn" href="https://icar-nrri.in/scientific-staff/#1528185596500-451e86c4-7baf" target="_blank" aria-label="Institute profile">
                                    <i class="fas fa-address-card"></i>
                                </a>
                                <a class="social-btn" href="https://www.linkedin.com/in/kutubuddin-molla-12415619/" target="_blank" aria-label="LinkedIn profile">
                                    <i class="fab fa-linkedin-in"></i>
                                </a>
                            </div>
                        </div>
                    </div>
                </div>
            </div>

            <!-- Second Row - 4 Members -->
            <div class="row row-cols-1 row-cols-md-2 row-cols-xl-4 g-4 mb-4">
                <div class="col">
                    <div class="card h-100 border-0 shadow team-member">
                        <div class="card-body text-center p-4">
                            <div class="team-member__avatar mx-auto mb-3">
                                <!-- no photo yet: initials avatar (add images/team/akash_500.png and restore the <img>) -->
                                <div class="team-member__photo team-member__initials" role="img" aria-label="Akash M Hosamani">AMH</div>
                            </div>
                            <h5 class="fw-semibold mb-1">Akash M Hosamani</h5>
                            <div class="text-primary fw-semibold small text-uppercase mb-2" style="letter-spacing:0.06em;">PhD Research Scholar</div>
                            <div class="small text-muted mb-1">Agricultural Bioinformatics Division</div>
                            <div class="small text-muted fst-italic mb-3">ICAR-IASRI, New Delhi</div>
                            <div class="d-flex justify-content-center gap-2">
                                <a class="social-btn" href="#" target="_blank" aria-label="Profile link">
                                    <i class="fas fa-address-card"></i>
                                </a>
                                <a class="social-btn" href="#" target="_blank" aria-label="LinkedIn profile">
                                    <i class="fab fa-linkedin-in"></i>
                                </a>
                            </div>
                        </div>
                    </div>
                </div>

                <div class="col">
                    <div class="card h-100 border-0 shadow team-member">
                        <div class="card-body text-center p-4">
                            <div class="team-member__avatar mx-auto mb-3">
                                <img class="team-member__photo" src="images/team/angadi_500.png" alt="Dr. Ulavappa B. Angadi">
                            </div>
                            <h5 class="fw-semibold mb-1">Dr. Ulavappa B. Angadi</h5>
                            <div class="text-primary fw-semibold small text-uppercase mb-2" style="letter-spacing:0.06em;">Principal Scientist</div>
                            <div class="small text-muted mb-1">Agricultural Bioinformatics Division</div>
                            <div class="small text-muted fst-italic mb-3">ICAR-IASRI, New Delhi</div>
                            <div class="d-flex justify-content-center gap-2">
                                <a class="social-btn" href="https://iasri-old.icar.gov.in/ub-angadi/" target="_blank" aria-label="Institute profile">
                                    <i class="fas fa-address-card"></i>
                                </a>
                                <a class="social-btn" href="https://www.linkedin.com/in/ulavappa-angadi-7b416736/" target="_blank" aria-label="LinkedIn profile">
                                    <i class="fab fa-linkedin-in"></i>
                                </a>
                            </div>
                        </div>
                    </div>
                </div>

                <div class="col">
                    <div class="card h-100 border-0 shadow team-member">
                        <div class="card-body text-center p-4">
                            <div class="team-member__avatar mx-auto mb-3">
                                <img class="team-member__photo" src="images/team/member_500.png" alt="Member">
                            </div>
                            <h5 class="fw-semibold mb-1">Member</h5>
                            <div class="text-primary fw-semibold small text-uppercase mb-2" style="letter-spacing:0.06em;">Current Designation</div>
                            <div class="small text-muted mb-1">Department or Division</div>
                            <div class="small text-muted fst-italic mb-3">Institute Details</div>
                            <div class="d-flex justify-content-center gap-2">
                                <a class="social-btn" href="#" target="_blank" aria-label="Profile link">
                                    <i class="fas fa-address-card"></i>
                                </a>
                                <a class="social-btn" href="#" target="_blank" aria-label="LinkedIn profile">
                                    <i class="fab fa-linkedin-in"></i>
                                </a>
                            </div>
                        </div>
                    </div>
                </div>

                <div class="col">
                    <div class="card h-100 border-0 shadow team-member">
                        <div class="card-body text-center p-4">
                            <div class="team-member__avatar mx-auto mb-3">
                                <img class="team-member__photo" src="images/team/member_500.png" alt="Member">
                            </div>
                            <h5 class="fw-semibold mb-1">Member</h5>
                            <div class="text-primary fw-semibold small text-uppercase mb-2" style="letter-spacing:0.06em;">Current Designation</div>
                            <div class="small text-muted mb-1">Department or Division</div>
                            <div class="small text-muted fst-italic mb-3">Institute Details</div>
                            <div class="d-flex justify-content-center gap-2">
                                <a class="social-btn" href="#" target="_blank" aria-label="Profile link">
                                    <i class="fas fa-address-card"></i>
                                </a>
                                <a class="social-btn" href="#" target="_blank" aria-label="LinkedIn profile">
                                    <i class="fab fa-linkedin-in"></i>
                                </a>
                            </div>
                        </div>
                    </div>
                </div>
            </div>

            <!-- Third Row - 2 Members -->
            <div class="row row-cols-1 row-cols-md-2 row-cols-xl-4 g-4 justify-content-center">
                <div class="col">
                    <div class="card h-100 border-0 shadow team-member">
                        <div class="card-body text-center p-4">
                            <div class="team-member__avatar mx-auto mb-3">
                                <img class="team-member__photo" src="images/team/member_500.png" alt="Member">
                            </div>
                            <h5 class="fw-semibold mb-1">Member</h5>
                            <div class="text-primary fw-semibold small text-uppercase mb-2" style="letter-spacing:0.06em;">Current Designation</div>
                            <div class="small text-muted mb-1">Department or Division</div>
                            <div class="small text-muted fst-italic mb-3">Institute Details</div>
                            <div class="d-flex justify-content-center gap-2">
                                <a class="social-btn" href="#" target="_blank" aria-label="Profile link">
                                    <i class="fas fa-address-card"></i>
                                </a>
                                <a class="social-btn" href="#" target="_blank" aria-label="LinkedIn profile">
                                    <i class="fab fa-linkedin-in"></i>
                                </a>
                            </div>
                        </div>
                    </div>
                </div>

                <div class="col">
                    <div class="card h-100 border-0 shadow team-member">
                        <div class="card-body text-center p-4">
                            <div class="team-member__avatar mx-auto mb-3">
                                <img class="team-member__photo" src="images/team/member_500.png" alt="Member">
                            </div>
                            <h5 class="fw-semibold mb-1">Member</h5>
                            <div class="text-primary fw-semibold small text-uppercase mb-2" style="letter-spacing:0.06em;">Current Designation</div>
                            <div class="small text-muted mb-1">Department or Division</div>
                            <div class="small text-muted fst-italic mb-3">Institute Details</div>
                            <div class="d-flex justify-content-center gap-2">
                                <a class="social-btn" href="#" target="_blank" aria-label="Profile link">
                                    <i class="fas fa-address-card"></i>
                                </a>
                                <a class="social-btn" href="#" target="_blank" aria-label="LinkedIn profile">
                                    <i class="fab fa-linkedin-in"></i>
                                </a>
                            </div>
                        </div>
                    </div>
                </div>
            </div>
        </div>
    </div>
</section>

<?php include_once 'footer.php'; ?>
