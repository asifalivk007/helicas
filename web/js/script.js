// HELI-Cas JavaScript Functionality

// ── API configuration ────────────────────────────────────────────────────────
// Set CAS_API_BASE as a global before this script to override (e.g. in a <script> tag):
//   window.CAS_API_BASE = 'http://<server-ip>:8000';
// Empty string = same origin (nginx proxies /api/ on production DO server)
// Override in footer.php for local testing: window.CAS_API_BASE = 'http://localhost:8000'
const API_BASE = (typeof window.CAS_API_BASE !== 'undefined')
    ? window.CAS_API_BASE.replace(/\/$/, '')
    : '';

// Polling interval (ms) while a job is running
const POLL_INTERVAL_MS = 5000;

document.addEventListener('DOMContentLoaded', function() {
    initializeComponents();
    setupEventListeners();
    setupResultActions();
    setupScrollAnimations();
    setupActiveNavigation();
    // Deep-link restore: if the URL carries ?job_id=<uuid>, resume viewing it.
    restoreJobFromURL();
});

// Result buttons, one listener for all of them (rows and the details modal are added later).
// The Content-Security-Policy in header.php blocks onclick="..." attributes.
function setupResultActions() {
    document.addEventListener('click', function (e) {
        const el = e.target.closest('[data-export], [data-details], [data-export-one], #jobLinkInput');
        if (!el) return;
        if (el.id === 'jobLinkInput')               el.select();
        else if (el.dataset.export !== undefined)    exportResults(el.dataset.export);
        else if (el.dataset.details !== undefined)   showSequenceDetails(Number(el.dataset.details));
        else if (el.dataset.exportOne !== undefined) exportSingleResult(Number(el.dataset.exportOne));
    });
}

// Initialize all components
function initializeComponents() {
    // Initialize smooth scrolling for navigation
    setupSmoothScrolling();
    
    // Initialize form validation
    setupFormValidation();
    
    // Initialize tooltips and popovers
    initializeBootstrapComponents();
    
    // Initialize charts if needed
    if (document.getElementById('summaryChart')) {
        initializeSummaryChart();
    }
}

// Setup all event listeners
function setupEventListeners() {
    // Input method toggle
    const textInputRadio = document.getElementById('textInput');
    const fileInputRadio = document.getElementById('fileInput');
    const textInputSection = document.getElementById('textInputSection');
    const fileInputSection = document.getElementById('fileInputSection');

    if (textInputRadio && fileInputRadio) {
        textInputRadio.addEventListener('change', function() {
            if (this.checked) {
                textInputSection.style.display = 'block';
                fileInputSection.style.display = 'none';
            }
        });

        fileInputRadio.addEventListener('change', function() {
            if (this.checked) {
                textInputSection.style.display = 'none';
                fileInputSection.style.display = 'block';
            }
        });
    }

    // Example button
    const exampleBtn = document.getElementById('exampleBtn');
    if (exampleBtn) {
        exampleBtn.addEventListener('click', loadExampleSequences);
    }

    // Form submission
    const analysisForm = document.getElementById('analysisForm');
    if (analysisForm) {
        analysisForm.addEventListener('submit', handleAnalysisSubmission);
    }

    // File upload handling
    const sequenceFile = document.getElementById('sequenceFile');
    if (sequenceFile) {
        sequenceFile.addEventListener('change', handleFileUpload);
    }

    // Navigation active state
    setupNavigationHighlighting();
}

// Smooth scrolling for navigation links
function setupSmoothScrolling() {
    const navLinks = document.querySelectorAll('a[href^="#"]');
    navLinks.forEach(link => {
        link.addEventListener('click', function(e) {
            e.preventDefault();
            const targetId = this.getAttribute('href').substring(1);
            const targetElement = document.getElementById(targetId);
            
            if (targetElement) {
                const offsetTop = targetElement.offsetTop - 80; // Account for fixed navbar
                window.scrollTo({
                    top: offsetTop,
                    behavior: 'smooth'
                });
            }
        });
    });
}

// Navigation highlighting based on scroll position
function setupNavigationHighlighting() {
    const sections = document.querySelectorAll('section[id]');
    const navLinks = document.querySelectorAll('.navbar-nav .nav-link');

    window.addEventListener('scroll', () => {
        const scrollPosition = window.scrollY + 100;

        sections.forEach(section => {
            const sectionTop = section.offsetTop;
            const sectionHeight = section.offsetHeight;
            const sectionId = section.getAttribute('id');

            if (scrollPosition >= sectionTop && scrollPosition < sectionTop + sectionHeight) {
                navLinks.forEach(link => {
                    link.classList.remove('active');
                    if (link.getAttribute('href') === `#${sectionId}`) {
                        link.classList.add('active');
                    }
                });
            }
        });
    });
}

// Initialize Bootstrap components
function initializeBootstrapComponents() {
    // Initialize tooltips
    const tooltipTriggerList = [].slice.call(document.querySelectorAll('[data-bs-toggle="tooltip"]'));
    tooltipTriggerList.map(function (tooltipTriggerEl) {
        return new bootstrap.Tooltip(tooltipTriggerEl);
    });

    // Initialize popovers
    const popoverTriggerList = [].slice.call(document.querySelectorAll('[data-bs-toggle="popover"]'));
    popoverTriggerList.map(function (popoverTriggerEl) {
        return new bootstrap.Popover(popoverTriggerEl);
    });
}

// Load example sequences
function loadExampleSequences() {
    const exampleSequences = `>sp|D3E4V5|CAS2_METRM CRISPR-associated endoribonuclease Cas2 OS=Methanobrevibacter ruminantium (strain ATCC 35063 / DSM 1093 / JCM 13430 / OCM 146 / M1) OX=634498 GN=cas2 PE=3 SV=1
MKVLVSFEIKFKTNKEKIISILKHFGFRRMQENLYFGDVEYDELYAMQSDIMENIREYDS
ILTIPICKSCYLKLNVFGRNLSFKDELYKIF`;
    
    const sequenceTextArea = document.getElementById('sequenceText');
    if (sequenceTextArea) {
        sequenceTextArea.value = exampleSequences;
        // Switch to text input if not already selected
        document.getElementById('textInput').checked = true;
        document.getElementById('textInputSection').style.display = 'block';
        document.getElementById('fileInputSection').style.display = 'none';
        
        // Show success message
        showNotification('Example sequences loaded successfully!', 'success');
    }
}

// Submission limits — must match api/config.py (MAX_SEQUENCES, MIN_SEQ_LENGTH,
// MAX_SEQ_LENGTH, MAX_FASTA_BYTES). Server re-checks; this is UX only.
const MAX_SEQUENCES   = 1;
const MIN_SEQ_LENGTH  = 85;
const MAX_SEQ_LENGTH  = 2000;
const MAX_FASTA_BYTES = 10 * 1024;

// Handle form submission
async function handleAnalysisSubmission(e) {
    e.preventDefault();

    const formData = new FormData(e.target);
    const inputMethod = formData.get('inputMethod');
    const jobNameEl = document.getElementById('jobName');
    const emailEl   = document.getElementById('email');
    const jobName   = jobNameEl ? jobNameEl.value.trim() : '';
    const email     = emailEl   ? emailEl.value.trim()   : '';

    // Light client-side email sanity check — server repeats this.
    if (email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
        showNotification('Please provide a valid email address (or leave it blank).', 'error');
        return;
    }

    if (inputMethod === 'textInput') {
        const sequences = document.getElementById('sequenceText').value.trim();
        if (!sequences) {
            showNotification('Please provide a protein sequence for analysis.', 'error');
            return;
        }
        const v = validateSequences(sequences);
        if (!v.ok) {
            showNotification(v.reason, 'error');
            return;
        }
        submitFastaText(sequences, jobName, email);
    } else {
        const fileInput = document.getElementById('sequenceFile');
        if (!fileInput.files || fileInput.files.length === 0) {
            showNotification('Please select a FASTA file to upload.', 'error');
            return;
        }
        const file = fileInput.files[0];
        if (file.size > MAX_FASTA_BYTES) {
            showNotification(
                `File exceeds maximum size (${MAX_FASTA_BYTES / 1024} KB). `
                + `One sequence per file, 85–2000 aa.`,
                'error'
            );
            return;
        }
        let text;
        try { text = await file.text(); }
        catch (err) {
            showNotification('Failed to read file: ' + err.message, 'error');
            return;
        }
        const v = validateSequences(text);
        if (!v.ok) {
            showNotification(v.reason, 'error');
            return;
        }
        submitFastaFile(file, jobName, email);
    }
}

// Validate FASTA text against submission limits.
// Returns { ok: true } or { ok: false, reason: "..." }.
// Counts residues as alphabetic chars only (tolerates whitespace, digits,
// and line wrapping). Server repeats these checks.
function validateSequences(fastaText) {
    if (!fastaText || !fastaText.trim()) {
        return { ok: false, reason: 'Empty FASTA input.' };
    }
    if (!fastaText.includes('>')) {
        return { ok: false, reason: "Input does not appear to be FASTA format (no '>' header found)." };
    }
    if (fastaText.length > MAX_FASTA_BYTES) {
        return { ok: false, reason: `FASTA exceeds maximum size (${MAX_FASTA_BYTES / 1024} KB).` };
    }

    const seqLens = [];
    let currentLen = null;
    for (const raw of fastaText.split(/\r?\n/)) {
        const line = raw.trim();
        if (!line) continue;
        if (line.startsWith('>')) {
            if (currentLen !== null) seqLens.push(currentLen);
            currentLen = 0;
        } else {
            if (currentLen === null) {
                return { ok: false, reason: "Sequence data found before any '>' header." };
            }
            for (const c of line) { if (/[A-Za-z]/.test(c)) currentLen += 1; }
        }
    }
    if (currentLen !== null) seqLens.push(currentLen);

    if (seqLens.length === 0) {
        return { ok: false, reason: 'No sequences found in FASTA input.' };
    }
    if (seqLens.length > MAX_SEQUENCES) {
        return {
            ok: false,
            reason: `At most ${MAX_SEQUENCES} sequence per submission is allowed (found ${seqLens.length}).`,
        };
    }
    for (const L of seqLens) {
        if (L < MIN_SEQ_LENGTH) {
            return { ok: false, reason: `Sequence too short (${L} aa). Minimum length is ${MIN_SEQ_LENGTH} aa.` };
        }
        if (L > MAX_SEQ_LENGTH) {
            return { ok: false, reason: `Sequence too long (${L} aa). Maximum length is ${MAX_SEQ_LENGTH} aa.` };
        }
    }
    return { ok: true };
}

// ── URL state helpers ─────────────────────────────────────────────────────────
// Deep-link support: persist the current job_id in the URL so a page reload or
// "back" action can reattach to an in-flight or completed job.

function setCurrentJobInURL(jobId) {
    const u = new URL(window.location.href);
    u.searchParams.set('job_id', jobId);
    history.replaceState({}, '', u.pathname + '?' + u.searchParams.toString() + (u.hash || ''));
    showJobLink(jobId);
}

// Copyable link to the job's results (the same view-job.php link the completion e-mail uses).
function showJobLink(jobId) {
    const bar = document.getElementById('jobLinkBar');
    const input = document.getElementById('jobLinkInput');
    if (!bar || !input || !jobId) return;
    const base = window.location.href.split('?')[0].replace(/[^/]*$/, '');
    input.value = `${base}view-job.php?job_id=${encodeURIComponent(jobId)}`;
    bar.style.display = 'block';
    const btn = document.getElementById('jobLinkCopyBtn');
    if (btn && !btn.dataset.bound) {
        btn.dataset.bound = '1';
        btn.addEventListener('click', async () => {
            try {
                await navigator.clipboard.writeText(input.value);
            } catch (_) {                      // older browsers / non-secure context
                input.select();
                document.execCommand('copy');
            }
            btn.innerHTML = '<i class="fas fa-check me-1"></i>Copied';
            setTimeout(() => { btn.innerHTML = '<i class="fas fa-copy me-1"></i>Copy'; }, 2000);
        });
    }
}

// Results are deleted from the server a set time after a job finishes, so an old
// link is expected to stop working. Say so, and stop offering to save the link.
function showJobGone() {
    const bar = document.getElementById('jobLinkBar');
    if (bar) bar.style.display = 'none';   // "come back to these results later" is now false
    const msg = 'These results are no longer on the server. Finished jobs are kept for '
              + '30 days and then deleted, so this link has most likely expired. If you '
              + 'saved the CSV, JSON or PDF export you still have the full result; '
              + 'otherwise please run the sequence again.';
    const box = document.getElementById('jobGoneAlert');
    if (box) {
        box.innerHTML = '<i class="fas fa-circle-exclamation me-2"></i>' + msg;
        box.style.display = 'block';
    } else {
        showNotification(msg, 'error');    // analysis.php has no alert box
    }
}

function clearJobInURL() {
    const u = new URL(window.location.href);
    u.searchParams.delete('job_id');
    const qs = u.searchParams.toString();
    history.replaceState({}, '', u.pathname + (qs ? '?' + qs : '') + (u.hash || ''));
}

function getJobIdFromURL() {
    return new URLSearchParams(window.location.search).get('job_id');
}

async function restoreJobFromURL() {
    // Only run on pages that host the submission/results UI
    if (!document.getElementById('processingIndicator') ||
        !document.getElementById('resultsContainer')) {
        return;
    }
    const jobId = getJobIdFromURL();
    if (!jobId) return;
    showJobLink(jobId);

    try {
        const resp = await fetch(`${API_BASE}/api/status/${encodeURIComponent(jobId)}`);
        if (resp.status === 404) {
            // Stale link: the job was purged after the retention window, or the id
            // is wrong. Explain it — otherwise the page just sits there empty.
            showJobGone();
            clearJobInURL();
            return;
        }
        if (!resp.ok) throw new Error(`Status check failed: ${resp.status}`);
        const status = await resp.json();

        if (status.status === 'completed') {
            showProcessingUI();                        // transient, until results arrive
            setProcessingJobLabel(status.job_name);
            await fetchAndShowResults(jobId);
        } else if (status.status === 'failed') {
            clearJobInURL();
            showNotification(
                `Previous job failed: ${status.error_msg || 'Unknown error'}`,
                'error'
            );
        } else {
            // queued or running — reattach polling
            showProcessingUI();
            setProcessingJobLabel(status.job_name);
            pollJobStatus(jobId);
        }
    } catch (err) {
        showNotification(`Could not restore previous job: ${err.message}`, 'error');
    }
}


// ── API submission helpers ────────────────────────────────────────────────────

async function submitFastaText(fastaText, jobName, email) {
    showProcessingUI();
    setProcessingJobLabel(jobName);
    // Cache per-sequence lengths so the results table can show them —
    // the API's per-sequence payload doesn't carry length.
    window.sequenceLengths = parseFastaLengths(fastaText);
    try {
        const body = { fasta: fastaText };
        if (jobName) body.job_name = jobName;
        if (email)   body.email    = email;
        const resp = await fetch(`${API_BASE}/api/analyze`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body),
        });
        if (!resp.ok) {
            const err = await resp.json().catch(() => ({}));
            throw new Error(err.detail || `Server error ${resp.status}`);
        }
        const { job_id } = await resp.json();
        setCurrentJobInURL(job_id);
        notifyJobQueued(job_id, email);
        pollJobStatus(job_id);
    } catch (err) {
        hideProcessingUI();
        showNotification(`Submission failed: ${err.message}`, 'error');
    }
}

async function submitFastaFile(file, jobName, email) {
    showProcessingUI();
    setProcessingJobLabel(jobName);
    try {
        try {
            const text = await file.text();
            window.sequenceLengths = parseFastaLengths(text);
        } catch (_) {
            window.sequenceLengths = {};
        }
        const fd = new FormData();
        fd.append('file', file);
        if (jobName) fd.append('job_name', jobName);
        if (email)   fd.append('email',    email);
        const resp = await fetch(`${API_BASE}/api/analyze/upload`, {
            method: 'POST',
            body: fd,
        });
        if (!resp.ok) {
            const err = await resp.json().catch(() => ({}));
            throw new Error(err.detail || `Server error ${resp.status}`);
        }
        const { job_id } = await resp.json();
        setCurrentJobInURL(job_id);
        notifyJobQueued(job_id, email);
        pollJobStatus(job_id);
    } catch (err) {
        hideProcessingUI();
        showNotification(`Upload failed: ${err.message}`, 'error');
    }
}

// Parse FASTA text into a {sequence_id: length} map. Uses the first
// whitespace-delimited token of each header as the id, matching how the
// prediction pipeline keys results. Non-letter chars are stripped from
// sequence lines before counting.
function parseFastaLengths(fastaText) {
    const map = {};
    if (!fastaText) return map;
    let currentId = null;
    let currentLen = 0;
    const lines = fastaText.split(/\r?\n/);
    for (const raw of lines) {
        const line = raw.trim();
        if (!line) continue;
        if (line.startsWith('>')) {
            if (currentId !== null) map[currentId] = currentLen;
            currentId = line.slice(1).trim().split(/\s+/)[0];
            currentLen = 0;
        } else if (currentId !== null) {
            currentLen += line.replace(/[^A-Za-z]/g, '').length;
        }
    }
    if (currentId !== null) map[currentId] = currentLen;
    return map;
}

function lookupLength(sequenceId) {
    const lens = window.sequenceLengths || {};
    const v = lens[sequenceId];
    return (typeof v === 'number' && v > 0) ? v : null;
}

// Length of a result: from the API when it sent one (the batch page has no cached lengths).
function resultLength(r) {
    return (typeof r.length === 'number' && r.length > 0) ? r.length : lookupLength(r.sequence_id);
}

function notifyJobQueued(jobId, email) {
    const tail = email
        ? ` We'll try to email ${email} when it finishes (best-effort — the job link above the progress bar always works).`
        : ` Keep this tab open, or copy the job link shown above the progress bar to return later.`;
    showNotification(`Job queued: ${jobId}.` + tail, 'info');
}

function showResultsSection() {
    const sec = document.getElementById('results');
    if (sec) sec.style.display = 'block';
}

function showProcessingUI() {
    showResultsSection();
    document.getElementById('resultsContainer').style.display = 'none';
    document.getElementById('processingIndicator').style.display = 'block';
    setProgressBar(5);
    document.getElementById('results').scrollIntoView({ behavior: 'smooth', block: 'start' });
}

function hideProcessingUI() {
    document.getElementById('processingIndicator').style.display = 'none';
}

function setProcessingJobLabel(name) {
    const el = document.getElementById('processingJobLabel');
    if (!el) return;
    if (name) {
        el.textContent = `Job: ${name}`;
        el.classList.remove('d-none');
    } else {
        el.textContent = '';
        el.classList.add('d-none');
    }
}

function setResultsJobLabel(name) {
    const el = document.getElementById('resultsJobLabel');
    if (!el) return;
    if (name) {
        el.textContent = `Job: ${name}`;
        el.classList.remove('d-none');
    } else {
        el.textContent = '';
        el.classList.add('d-none');
    }
}

function setProgressBar(pct) {
    const bar = document.getElementById('progressBar');
    if (bar) bar.style.width = Math.min(pct, 100) + '%';
}

async function pollJobStatus(jobId) {
    // Animate progress bar slowly while waiting
    let fakeProgress = 10;
    const progressTimer = setInterval(() => {
        fakeProgress = Math.min(fakeProgress + 2, 90);
        setProgressBar(fakeProgress);
    }, 3000);

    let attempt = 0;
    // Jobs may wait in the queue behind others (or for the compute server to
    // reconnect), so allow up to ~6 h of polling before giving up.
    const maxAttempts = 6 * 3600 * 1000 / POLL_INTERVAL_MS;
    // Tolerate brief network / server hiccups instead of abandoning the job.
    const maxConsecutiveErrors = 5;
    let consecutiveErrors = 0;

    const poll = async () => {
        attempt++;
        if (attempt > maxAttempts) {
            clearInterval(progressTimer);
            hideProcessingUI();
            showNotification('Still not finished after several hours. Your job link stays valid — '
                + 'reload this page later to check again.', 'warning');
            return;
        }

        try {
            const resp = await fetch(`${API_BASE}/api/status/${encodeURIComponent(jobId)}`);
            if (resp.status === 404) throw Object.assign(new Error('Job not found'), { fatal: true });
            if (!resp.ok) throw new Error(`Status check failed: ${resp.status}`);
            const status = await resp.json();
            consecutiveErrors = 0;

            // Keep the processing banner's job-name line in sync on every poll
            // (matters when the page was reloaded mid-run — we want the label
            // restored from the server rather than lost with the JS state).
            setProcessingJobLabel(status.job_name);

            // Update progress label if available
            if (status.progress) {
                const label = document.getElementById('progressLabel');
                if (label) label.textContent = status.progress;
            }

            if (status.status === 'completed') {
                clearInterval(progressTimer);
                setProgressBar(100);
                await fetchAndShowResults(jobId);
            } else if (status.status === 'failed') {
                clearInterval(progressTimer);
                hideProcessingUI();
                showNotification(`Analysis failed: ${status.error_msg || 'Unknown error'}`, 'error');
            } else {
                // queued or running — keep polling
                setTimeout(poll, POLL_INTERVAL_MS);
            }
        } catch (err) {
            consecutiveErrors++;
            if (!err.fatal && consecutiveErrors < maxConsecutiveErrors) {
                setTimeout(poll, POLL_INTERVAL_MS * 2);
                return;
            }
            clearInterval(progressTimer);
            hideProcessingUI();
            showNotification(`Polling error: ${err.message}`, 'error');
        }
    };

    setTimeout(poll, POLL_INTERVAL_MS);
}

async function fetchAndShowResults(jobId) {
    try {
        const resp = await fetch(`${API_BASE}/api/results/${encodeURIComponent(jobId)}`);
        if (!resp.ok) throw new Error(`Results fetch failed: ${resp.status}`);
        const data = await resp.json();
        // a page opened by the job link has no cached lengths: take them from the API
        window.sequenceLengths = window.sequenceLengths || {};
        for (const r of data.results || []) {
            if (typeof r.length === 'number' && !(r.sequence_id in window.sequenceLengths)) {
                window.sequenceLengths[r.sequence_id] = r.length;
            }
        }
        hideProcessingUI();
        setResultsJobLabel(data.job_name);
        displayResults(data.results);
        showResultsSection();
        document.getElementById('resultsContainer').style.display = 'block';
        initializeSummaryChart(data.results);
        showNotification(`Analysis complete — ${data.n_sequences} sequence(s) classified.`, 'success');
    } catch (err) {
        hideProcessingUI();
        showNotification(`Could not retrieve results: ${err.message}`, 'error');
    }
}

// Legacy stub — kept so any remaining references don't throw
function startAnalysisSimulation(sequences) {
    submitFastaText(sequences);
}

// Parse FASTA sequences
function parseSequences(sequences) {
    const lines = sequences.split('\n');
    const parsedSequences = [];
    let currentSequence = null;
    
    for (let line of lines) {
        line = line.trim();
        if (line.startsWith('>')) {
            if (currentSequence) {
                parsedSequences.push(currentSequence);
            }
            currentSequence = {
                id: line.substring(1),
                sequence: ''
            };
        } else if (line && currentSequence) {
            currentSequence.sequence += line;
        }
    }
    
    if (currentSequence) {
        parsedSequences.push(currentSequence);
    }
    
    return parsedSequences;
}

// (simulateProgress, completeAnalysis, generateMockResults removed — replaced by real API)

// Escape text before it goes into an HTML string. sequence_id comes straight from the
// submitted FASTA header, so anyone can put markup in it and share the job link.
function escapeHtml(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    }[c]));
}

// Display results in table
// Accepts array of SequenceResult objects from the API:
//   { sequence_id, prediction, probability, fold_votes }
function displayResults(results) {
    const tbody = document.querySelector('#resultsTable tbody');
    tbody.innerHTML = '';

    results.forEach((result, index) => {
        const pct = (result.probability * 100).toFixed(1);
        const length = resultLength(result);
        const lengthCell = length !== null
            ? `${length} <span class="text-muted small">aa</span>`
            : `<span class="text-muted">—</span>`;
        const row = document.createElement('tr');
        row.innerHTML = `
            <td class="fw-bold">${escapeHtml(result.sequence_id)}</td>
            <td>${lengthCell}</td>
            <td>
                <span class="badge ${getCasTypeBadgeClass(result.prediction)}">
                    ${escapeHtml(result.prediction)}
                </span>
            </td>
            <td>
                <div class="d-flex align-items-center">
                    <span class="me-2">${pct}%</span>
                    <div class="progress flex-grow-1" style="height: 8px;">
                        <div class="progress-bar ${getConfidenceBarClass(result.probability * 100)}"
                             style="width: ${pct}%"></div>
                    </div>
                </div>
            </td>
            <td>${Number(result.fold_votes)} / 5</td>
            <td>
                <button class="btn btn-sm btn-outline-primary" data-details="${index}">
                    <i class="fas fa-eye"></i> Details
                </button>
            </td>
        `;
        tbody.appendChild(row);
    });

    // Store results globally for export
    window.analysisResults = results;
}

// Get CSS class for prediction badge
function getCasTypeBadgeClass(prediction) {
    return prediction === 'Cas' ? 'bg-success' : 'bg-secondary';
}

// Get CSS class for confidence bar
function getConfidenceBarClass(confidence) {
    if (confidence >= 90) return 'bg-success';
    if (confidence >= 70) return 'bg-warning';
    return 'bg-danger';
}

// Initialize summary chart (Cas vs Non-Cas counts)
function initializeSummaryChart(results = null) {
    const ctx = document.getElementById('summaryChart');
    if (!ctx) return;

    let labels, data;

    if (results && results.length > 0) {
        const nCas    = results.filter(r => r.prediction === 'Cas').length;
        const nNonCas = results.length - nCas;
        labels = ['Cas', 'Non-Cas'];
        data   = [nCas, nNonCas];
    } else {
        labels = ['Cas', 'Non-Cas'];
        data   = [0, 0];
    }

    if (window.summaryChart instanceof Chart) {
        window.summaryChart.destroy();
    }

    window.summaryChart = new Chart(ctx, {
        type: 'doughnut',
        data: {
            labels: labels,
            datasets: [{
                data: data,
                backgroundColor: ['#198754', '#6c757d'],
                borderWidth: 2,
                borderColor: '#fff'
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: {
                    position: 'bottom',
                    labels: { padding: 15, usePointStyle: true }
                }
            }
        }
    });
}

// Show sequence details modal
function showSequenceDetails(index) {
    const result = window.analysisResults[index];
    if (!result) return;

    const pct = (result.probability * 100).toFixed(1);
    const modalHtml = `
        <div class="modal fade" id="sequenceModal" tabindex="-1">
            <div class="modal-dialog modal-lg">
                <div class="modal-content">
                    <div class="modal-header">
                        <h5 class="modal-title">
                            <i class="fas fa-dna me-2"></i>${escapeHtml(result.sequence_id)}
                        </h5>
                        <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
                    </div>
                    <div class="modal-body">
                        <div class="row mb-3">
                            <div class="col-md-6">
                                <strong>Prediction:</strong>
                                <span class="badge ${getCasTypeBadgeClass(result.prediction)} ms-2">
                                    ${escapeHtml(result.prediction)}
                                </span>
                            </div>
                            <div class="col-md-6">
                                <strong>Probability:</strong> ${pct}%
                            </div>
                        </div>
                        <div class="row mb-3">
                            <div class="col-md-6">
                                <strong>Length:</strong>
                                ${resultLength(result) !== null
                                    ? `${resultLength(result)} aa`
                                    : '<span class="text-muted">unknown</span>'}
                            </div>
                            <div class="col-md-6">
                                <strong>Fold votes (Cas):</strong> ${Number(result.fold_votes)} / 5
                            </div>
                        </div>
                        <div class="row mb-3">
                            <div class="col-md-6">
                                <strong>Majority vote:</strong>
                                ${result.fold_votes >= 3
                                    ? '<span class="text-success">Pass (&ge;3/5)</span>'
                                    : '<span class="text-secondary">Fail (&lt;3/5)</span>'}
                            </div>
                        </div>
                    </div>
                    <div class="modal-footer">
                        <button type="button" class="btn btn-secondary" data-bs-dismiss="modal">Close</button>
                        <button type="button" class="btn btn-primary" data-export-one="${index}">
                            <i class="fas fa-download me-1"></i>Export
                        </button>
                    </div>
                </div>
            </div>
        </div>
    `;

    const existingModal = document.getElementById('sequenceModal');
    if (existingModal) existingModal.remove();

    document.body.insertAdjacentHTML('beforeend', modalHtml);
    const modal = new bootstrap.Modal(document.getElementById('sequenceModal'));
    modal.show();
    document.getElementById('sequenceModal').addEventListener('hidden.bs.modal', function() {
        this.remove();
    });
}

// Export results in different formats
function exportResults(format) {
    if (!window.analysisResults) {
        showNotification('No results to export', 'error');
        return;
    }
    
    const results = window.analysisResults;
    let content, filename, mimeType;
    
    switch (format) {
        case 'csv':
            content = generateCSV(results);
            filename = 'heli-cas_results.csv';
            mimeType = 'text/csv';
            break;
        case 'json':
            content = JSON.stringify(results, null, 2);
            filename = 'heli-cas_results.json';
            mimeType = 'application/json';
            break;
        case 'pdf':
            exportPDF(results);
            return;
        default:
            showNotification('Unknown export format', 'error');
            return;
    }

    // Create and trigger download
    const blob = new Blob([content], { type: mimeType });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);

    showNotification(`Results exported as ${format.toUpperCase()}`, 'success');
}

// Export results as a PDF report using jsPDF + AutoTable (loaded in footer.php).
function exportPDF(results, filename = 'heli-cas_results.pdf', jobName = '') {
    const jspdfNs = window.jspdf || {};
    const JsPDF = jspdfNs.jsPDF || window.jsPDF;
    if (!JsPDF) {
        showNotification('PDF library failed to load. Check your network.', 'error');
        return;
    }

    const doc = new JsPDF({ orientation: 'portrait', unit: 'pt', format: 'a4' });
    const marginX = 40;
    let y = 48;

    doc.setFont('helvetica', 'bold');
    doc.setFontSize(16);
    doc.text('HELI-Cas — Prediction Report', marginX, y);
    y += 20;

    doc.setFont('helvetica', 'normal');
    doc.setFontSize(10);
    const jobLabelEl = document.getElementById('resultsJobLabel');
    const jobLabel   = jobName || (jobLabelEl && !jobLabelEl.classList.contains('d-none')
        ? jobLabelEl.textContent.replace(/^Job:\s*/, '').trim() : '');
    const generated  = new Date().toLocaleString();
    if (jobLabel) { doc.text(`Job: ${jobLabel}`, marginX, y); y += 14; }
    doc.text(`Generated: ${generated}`, marginX, y); y += 14;

    const nCas    = results.filter(r => r.prediction === 'Cas').length;
    const nNonCas = results.length - nCas;
    doc.text(`Total sequences: ${results.length}   Cas: ${nCas}   Non-Cas: ${nNonCas}`,
             marginX, y);
    y += 18;

    const head = [['Sequence ID', 'Length', 'Prediction', 'Probability', 'Fold Votes']];
    const body = results.map(r => {
        const len = resultLength(r);
        return [
            String(r.sequence_id),
            len !== null ? String(len) : '—',
            r.prediction,
            (r.probability * 100).toFixed(1) + '%',
            `${r.fold_votes} / 5`,
        ];
    });

    if (typeof doc.autoTable === 'function') {
        doc.autoTable({
            head, body,
            startY: y,
            margin: { left: marginX, right: marginX },
            styles: { fontSize: 9, cellPadding: 4, overflow: 'linebreak' },
            headStyles: { fillColor: [25, 135, 84], textColor: 255 },
            alternateRowStyles: { fillColor: [245, 247, 250] },
            columnStyles: {
                0: { cellWidth: 140 },
                1: { cellWidth: 50, halign: 'right' },
                2: { cellWidth: 70 },
                3: { cellWidth: 70, halign: 'right' },
                4: { cellWidth: 70, halign: 'right' },
            },
        });
    } else {
        // Very unlikely — autoTable plugin failed to attach. Fall back to plain text.
        doc.setFontSize(9);
        body.forEach(row => {
            if (y > 780) { doc.addPage(); y = 48; }
            doc.text(row.join('   '), marginX, y);
            y += 12;
        });
    }

    doc.save(filename);
    showNotification('Results exported as PDF', 'success');
}

// Quote a CSV text field. Spreadsheets run a cell that starts with = + - @ as a formula,
// and the text comes from the submitted FASTA header, so those get a leading apostrophe.
function csvText(s) {
    s = String(s == null ? '' : s);
    if (/^[=+\-@\t\r]/.test(s)) s = "'" + s;
    return `"${s.replace(/"/g, '""')}"`;
}

// Generate CSV content
function generateCSV(results) {
    const headers = ['Sequence_ID', 'Length', 'Prediction', 'Probability', 'Fold_Votes'];
    const rows = [headers.join(',')];

    results.forEach(result => {
        const length = resultLength(result);
        const row = [
            csvText(result.sequence_id),
            length !== null ? length : '',
            result.prediction,
            result.probability.toFixed(4),
            result.fold_votes
        ];
        rows.push(row.join(','));
    });

    return rows.join('\n');
}

// Export single result
function exportSingleResult(index) {
    const result = window.analysisResults[index];
    const content = JSON.stringify([result], null, 2);
    const filename = `${result.sequence_id}_result.json`;
    
    const blob = new Blob([content], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
    
    showNotification(`Single result exported for ${result.sequence_id}`, 'success');
}

// Handle file upload — validates client-side, actual upload happens on form submit
function handleFileUpload(e) {
    const file = e.target.files[0];
    if (!file) return;

    if (file.size > 10 * 1024 * 1024) {
        showNotification('File size exceeds 10 MB limit', 'error');
        e.target.value = '';
        return;
    }

    const allowedExtensions = ['.fasta', '.fa', '.txt'];
    const isValid = allowedExtensions.some(ext => file.name.toLowerCase().endsWith(ext));
    if (!isValid) {
        showNotification('Please upload a FASTA file (.fasta, .fa, .txt)', 'error');
        e.target.value = '';
        return;
    }

    showNotification(`File "${file.name}" ready — click Analyze to submit.`, 'info');
}

// Setup form validation
function setupFormValidation() {
    const forms = document.querySelectorAll('.needs-validation');
    forms.forEach(form => {
        form.addEventListener('submit', function(e) {
            if (!form.checkValidity()) {
                e.preventDefault();
                e.stopPropagation();
            }
            form.classList.add('was-validated');
        });
    });
}

// Setup scroll animations
function setupScrollAnimations() {
    const animatedElements = document.querySelectorAll('.scroll-animate');
    
    const observer = new IntersectionObserver((entries) => {
        entries.forEach(entry => {
            if (entry.isIntersecting) {
                entry.target.classList.add('active');
            }
        });
    }, {
        threshold: 0.1,
        rootMargin: '0px 0px -100px 0px'
    });
    
    animatedElements.forEach(el => {
        observer.observe(el);
    });
}

// Show notification
function showNotification(message, type = 'info') {
    // Create notification element
    const notification = document.createElement('div');
    notification.className = `alert alert-${type === 'error' ? 'danger' : type} alert-dismissible fade show position-fixed`;
    notification.style.cssText = 'top: 100px; right: 20px; z-index: 9999; min-width: 300px;';
    
    const icon = {
        success: 'check-circle',
        error: 'exclamation-triangle',
        warning: 'exclamation-circle',
        info: 'info-circle'
    }[type] || 'info-circle';
    
    notification.innerHTML = `
        <i class="fas fa-${icon} me-2"></i>${escapeHtml(message)}
        <button type="button" class="btn-close" data-bs-dismiss="alert"></button>
    `;
    
    document.body.appendChild(notification);
    
    // Auto-remove after 5 seconds
    setTimeout(() => {
        if (notification.parentNode) {
            notification.remove();
        }
    }, 5000);
}

// Utility function to debounce function calls
function debounce(func, wait) {
    let timeout;
    return function executedFunction(...args) {
        const later = () => {
            clearTimeout(timeout);
            func(...args);
        };
        clearTimeout(timeout);
        timeout = setTimeout(later, wait);
    };
}

// Setup active navigation highlighting
function setupActiveNavigation() {
    const navLinks = document.querySelectorAll('.navbar-nav .nav-link');
    
    // Function to update active navigation based on current page
    function updateActiveNav() {
        // Get current page filename
        const currentPath = window.location.pathname;
        const currentPage = currentPath.split('/').pop().replace('.php', '') || 'index';
        
        // Remove active class from all links
        navLinks.forEach(link => {
            link.classList.remove('active');
        });
        
        // Add active class to current page link
        navLinks.forEach(link => {
            const linkPage = link.getAttribute('data-page');
            
            // Handle index page (home)
            if ((currentPage === 'index' || currentPage === '') && linkPage === 'index') {
                link.classList.add('active');
            }
            // Handle other pages
            else if (linkPage === currentPage) {
                link.classList.add('active');
            }
        });
    }
    
    // Update on page load
    updateActiveNav();
}