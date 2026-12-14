<?php include_once 'header.php'; ?>

<style>
    /* Page-scoped polish — inherits the site's --primary/--secondary/--info/--light/--dark tokens from style.css */
    .contact-section { background: var(--bs-light, #f8f9fa); }

    .contact-section .section-header h2 {
        /* Reuse the site's animated underline pattern from style.css (.section-header h2::after) */
        display: inline-block;
    }

    /* Card body */
    .contact-card {
        border-radius: 1rem;
        overflow: hidden;
        background: #ffffff;
        height: 100%;
        position: relative;
        /* Existing global .card:hover rule in style.css provides the translate/shadow lift */
    }

    /* Thin accent ribbon at the top of each card, green gradient on-brand */
    .contact-card::before {
        content: '';
        position: absolute;
        top: 0; left: 0; right: 0;
        height: 4px;
        background: linear-gradient(90deg, var(--primary-color) 0%, var(--secondary-color) 100%);
    }

    .contact-card .card-icon {
        width: 72px;
        height: 72px;
        border-radius: 50%;
        display: flex;
        align-items: center;
        justify-content: center;
        margin: 0 auto 1.25rem;
        background: linear-gradient(135deg, var(--primary-color) 0%, var(--secondary-color) 100%);
        box-shadow: 0 8px 24px rgba(79, 119, 45, 0.25);
        transition: transform 0.3s ease;
    }

    .contact-card:hover .card-icon { transform: scale(1.08) rotate(-4deg); }

    .contact-card .card-icon i {
        font-size: 1.75rem;
        color: #ffffff;
    }

    .contact-card h3 {
        font-size: 0.78rem;
        font-weight: 600;
        letter-spacing: 0.12em;
        text-transform: uppercase;
        color: var(--success-color);
        margin-bottom: 0.5rem;
    }

    .contact-card .contact-name {
        font-size: 1.15rem;
        color: var(--dark-color);
        font-weight: 700;
        margin-bottom: 0.25rem;
        line-height: 1.3;
    }

    .contact-card .contact-designation {
        font-size: 0.95rem;
        color: #5a6b4a;
        margin-bottom: 0.15rem;
    }

    .contact-card .contact-institute {
        font-size: 0.875rem;
        color: var(--primary-color);
        font-weight: 600;
        margin-bottom: 1.25rem;
    }

    .contact-card .contact-email {
        padding-top: 1rem;
        border-top: 1px solid rgba(79, 119, 45, 0.12);
    }

    .contact-card .contact-email a {
        color: var(--secondary-color);
        text-decoration: none;
        font-weight: 500;
        font-size: 0.95rem;
        display: inline-flex;
        align-items: center;
        gap: 0.5rem;
        padding: 0.4rem 0.85rem;
        border-radius: 2rem;
        background: var(--info-color);
        transition: background-color 0.25s ease, color 0.25s ease, transform 0.25s ease;
        word-break: break-word;
    }

    .contact-card .contact-email a:hover,
    .contact-card .contact-email a:focus {
        background: var(--primary-color);
        color: #ffffff;
        transform: translateY(-1px);
        outline: none;
    }

    .contact-card .contact-email a:focus-visible {
        outline: 2px solid var(--primary-color);
        outline-offset: 3px;
    }

    @media (max-width: 576px) {
        .contact-card .card-icon { width: 60px; height: 60px; }
        .contact-card .card-icon i { font-size: 1.4rem; }
        .contact-card .contact-name { font-size: 1.05rem; }
    }
</style>

<section id="contact" class="contact-section section-padding">
    <div class="container">
        <div class="row">
            <div class="col-lg-8 mx-auto">
                <div class="section-header text-center mb-5">
                    <h2 class="display-5 fw-bold">Contact Us</h2>
                    <p class="lead">Reach out to the HELI-Cas team for questions, collaborations, or feedback.</p>
                </div>
            </div>
        </div>

        <div class="contact-cards">
            <div class="row g-4 justify-content-center">
                <!-- Contact 1 -->
                <div class="col-md-6 col-lg-4">
                    <div class="card contact-card shadow-lg border-0 text-center p-4">
                        <div class="card-icon">
                            <i class="fas fa-user-tie"></i>
                        </div>
                        <h3>Contact 1</h3>
                        <div class="contact-name">Asif Ali Vadakkethil</div>
                        <div class="contact-designation">PhD Scholar</div>
                        <div class="contact-institute">ICAR-IASRI, New Delhi</div>
                        <div class="contact-email">
                            <a href="mailto:asifalivk7@gmail.com" aria-label="Email Asif Ali Vadakkethil at asifalivk7@gmail.com"><i class="fas fa-envelope"></i> asifalivk7@gmail.com</a>
                        </div>
                    </div>
                </div>

                <!-- Contact 2 -->
                <div class="col-md-6 col-lg-4">
                    <div class="card contact-card shadow-lg border-0 text-center p-4">
                        <div class="card-icon">
                            <i class="fas fa-user-tie"></i>
                        </div>
                        <h3>Contact 2</h3>
                        <div class="contact-name">Dr. Mir Asif Iquebal</div>
                        <div class="contact-designation">Principal Scientist</div>
                        <div class="contact-institute">ICAR-IASRI, New Delhi</div>
                        <div class="contact-email">
                            <a href="mailto:jiqubal@gmail.com" aria-label="Email Dr. Mir Asif Iquebal at jiqubal@gmail.com"><i class="fas fa-envelope"></i> jiqubal@gmail.com</a>
                        </div>
                    </div>
                </div>

                <!-- Contact 3 -->
                <div class="col-md-6 col-lg-4">
                    <div class="card contact-card shadow-lg border-0 text-center p-4">
                        <div class="card-icon">
                            <i class="fas fa-user-tie"></i>
                        </div>
                        <h3>Contact 3</h3>
                        <div class="contact-name">Dr. Kutubuddin Ali Molla</div>
                        <div class="contact-designation">Senior Scientist</div>
                        <div class="contact-institute">ICAR-CRRI, Cuttack</div>
                        <div class="contact-email">
                            <a href="mailto:kutubjoy@gmail.com" aria-label="Email Dr. Kutubuddin Ali Molla at kutubjoy@gmail.com"><i class="fas fa-envelope"></i> kutubjoy@gmail.com</a>
                        </div>
                    </div>
                </div>
            </div>
        </div>
    </div>
</section>

<?php include_once 'footer.php'; ?>
