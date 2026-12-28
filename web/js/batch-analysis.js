// ─────────────────────────────────────────────────────────────────────────────
//  batch-analysis.js — drives batch-analysis.php
//
//  Each file selected by the user is submitted as its own /api/analyze/upload
//  job (the API accepts one sequence per submission). Job metadata is stored
//  in localStorage so the batch table survives page reloads. Status is polled
//  for any job that hasn't reached a terminal state yet.
//
//  Relies on helpers defined in js/script.js (loaded via footer.php):
//      MAX_FASTA_BYTES, MAX_SEQUENCES, MIN_SEQ_LENGTH, MAX_SEQ_LENGTH,
//      validateSequences(), parseFastaLengths(), generateCSV(), exportPDF(),
//      showNotification(), lookupLength(), window.CAS_API_BASE
// ─────────────────────────────────────────────────────────────────────────────

(function () {
    const STORAGE_KEY          = 'cas_batch_jobs';
    const BATCH_MAX_SEQUENCES  = 5;
    const BATCH_MAX_FILE_BYTES = 50 * 1024;   // 50 KB — room for 5 seqs of up to 2000 aa each plus headers
    const POLL_MS              = 7000;
    const TERMINAL             = new Set(['completed', 'failed']);

    // ── Template data: 3 smallest Cas + 2 smallest Non-Cas from
    //    the training set (data/training_set/cas_sequences.fasta,
    //    all within the 85–2000 aa + 10 KB limits), placed alternating.
    const TEMPLATE_FILES = [
        {
            filename: '01_cas_D3E4V5.fasta',
            label:    'Cas',
            accession:'D3E4V5',
            desc:     'CAS2_METRM — CRISPR-associated endoribonuclease Cas2 (Methanobrevibacter ruminantium)',
            header:   'sp|D3E4V5|CAS2_METRM CRISPR-associated endoribonuclease Cas2 OS=Methanobrevibacter ruminantium GN=cas2 PE=3 SV=1',
            sequence: 'MKVLVSFEIKFKTNKEKIISILKHFGFRRMQENLYFGDVEYDELYAMQSDIMENIREYDSILTIPICKSCYLKLNVFGRNLSFKDELYKIF',
        },
        {
            filename: '02_noncas_H9L478.fasta',
            label:    'Non-Cas',
            accession:'H9L478',
            desc:     'PDUJ_SALTY — Bacterial microcompartment shell protein PduJ (Salmonella typhimurium)',
            header:   'sp|H9L478|PDUJ_SALTY Bacterial microcompartment shell protein PduJ OS=Salmonella typhimurium GN=pduJ PE=1 SV=1',
            sequence: 'MNNALGLVETKGLVGAIEAADAMVKSANVQLVGYEKIGSGLVTVMVRGDVGAVKAAVDAGSAAASVVGEVKSCHVIPRPHSDVEAILPKSA',
        },
        {
            filename: '03_cas_Q05E21.fasta',
            label:    'Cas',
            accession:'Q05E21',
            desc:     'CAS2_AERPE — CRISPR-associated endoribonuclease Cas2 (Aeropyrum pernix)',
            header:   'sp|Q05E21|CAS2_AERPE CRISPR-associated endoribonuclease Cas2 OS=Aeropyrum pernix GN=cas2 PE=3 SV=1',
            sequence: 'MVYVLIAYDISNDSKRLKAAQKLLQMGFARVQKSVYIAKGGRSLAKEAYRALQRLADSGKDKIMVMVIPGDSVRDAYGLGGSLEDGKRVVVV',
        },
        {
            filename: '04_noncas_Q9FIC3.fasta',
            label:    'Non-Cas',
            accession:'Q9FIC3',
            desc:     'BOLA2_ARATH — Protein BOLA2 (Arabidopsis thaliana)',
            header:   'sp|Q9FIC3|BOLA2_ARATH Protein BOLA2 OS=Arabidopsis thaliana GN=BOLA2 PE=1 SV=1',
            sequence: 'MVTKEQVEASLTSKLKPIHLEVIDISGGCGSSFEVEVVSEQFEGKRLLERHRMVNAALEEEMKEIHALSIKKAQTPQQWKPPSQDSATLTKDA',
        },
        {
            filename: '05_cas_A1RZT9.fasta',
            label:    'Cas',
            accession:'A1RZT9',
            desc:     'CAS2_THEPD — CRISPR-associated endoribonuclease Cas2 (Thermofilum pendens)',
            header:   'sp|A1RZT9|CAS2_THEPD CRISPR-associated endoribonuclease Cas2 OS=Thermofilum pendens GN=cas2 PE=3 SV=1',
            sequence: 'MIVIVAYDISDEDRRGRLRRYLRRLGLARVNRSVYAGPGTATTAELVAERAKEIVEEGDSVFVIVVREDEYQRAHVFDGRDYYIVSERKYEVY',
        },
    ];

    const pollTimers = new Map();   // job_id → timer handle
    let   selectedFile    = null;   // single File chosen by the user
    let   parsedSequences = [];     // [{id, header, sequence}] once the file is parsed+validated

    // ── DOM ready ─────────────────────────────────────────────────────────────
    document.addEventListener('DOMContentLoaded', function () {
        wireUploadUI();
        wireSubmitButton();
        wireClearHistoryButton();
        wireTemplateAndHelpButtons();
        populateHelpModalTable();
        renderBatchTable();

        // Resume polling on any in-flight jobs from previous sessions
        loadJobs().forEach(job => {
            if (!TERMINAL.has(job.status)) schedulePoll(job.job_id);
        });
    });

    // ── Upload UI wiring ──────────────────────────────────────────────────────
    function wireUploadUI() {
        const zone    = document.getElementById('batchUploadZone');
        const input   = document.getElementById('batchFileInput');
        const browse  = document.getElementById('batchBrowseBtn');

        browse.addEventListener('click', () => input.click());
        zone.addEventListener('click',  (e) => {
            // Click on the zone (but not the inner button) also opens picker
            if (e.target === browse || browse.contains(e.target)) return;
            input.click();
        });
        input.addEventListener('change', (e) => {
            setFile((e.target.files || [])[0] || null);
            e.target.value = '';  // allow re-selecting the same file
        });

        ['dragenter', 'dragover'].forEach(evt => {
            zone.addEventListener(evt, (e) => {
                e.preventDefault();
                zone.classList.add('border-success', 'bg-light');
            });
        });
        ['dragleave', 'drop'].forEach(evt => {
            zone.addEventListener(evt, (e) => {
                e.preventDefault();
                zone.classList.remove('border-success', 'bg-light');
            });
        });
        zone.addEventListener('drop', (e) => {
            const files = Array.from(e.dataTransfer.files || []);
            if (files.length > 1) {
                showNotification('Only one file per batch; using the first. Put all sequences into a single multi-FASTA.', 'warning');
            }
            setFile(files[0] || null);
        });
    }

    // Parse FASTA text → array of {id, header, sequence, length}.
    // `id` is the first whitespace-delimited token after '>', matching the
    // pipeline's sequence_id convention.
    function parseFastaRecords(text) {
        const out = [];
        let hdr = null, seq = [];
        for (const raw of (text || '').split(/\r?\n/)) {
            const line = raw.trim();
            if (!line) continue;
            if (line.startsWith('>')) {
                if (hdr !== null) out.push(makeRec(hdr, seq));
                hdr = line.slice(1);
                seq = [];
            } else if (hdr !== null) {
                seq.push(line);
            }
        }
        if (hdr !== null) out.push(makeRec(hdr, seq));
        return out;
    }
    function makeRec(hdr, seqLines) {
        const cleaned = seqLines.join('').replace(/[^A-Za-z]/g, '');
        const id = hdr.trim().split(/\s+/)[0] || '(unnamed)';
        return { id, header: hdr, sequence: cleaned, length: cleaned.length };
    }

    // Batch-specific validator — allows 1..BATCH_MAX_SEQUENCES records,
    // each within the analysis.php per-sequence length bounds.
    function validateBatchFasta(text, fileSize) {
        if (fileSize != null && fileSize > BATCH_MAX_FILE_BYTES) {
            return { ok: false, reason: `File exceeds maximum size (${BATCH_MAX_FILE_BYTES / 1024} KB).` };
        }
        if (!text || !text.trim()) {
            return { ok: false, reason: 'Empty FASTA input.' };
        }
        if (!text.includes('>')) {
            return { ok: false, reason: "Input does not appear to be FASTA format (no '>' header found)." };
        }
        const recs = parseFastaRecords(text);
        if (recs.length === 0) {
            return { ok: false, reason: 'No sequences found in FASTA input.' };
        }
        if (recs.length > BATCH_MAX_SEQUENCES) {
            return { ok: false, reason: `At most ${BATCH_MAX_SEQUENCES} sequences per batch (found ${recs.length}).` };
        }
        for (const r of recs) {
            if (r.length < MIN_SEQ_LENGTH) {
                return { ok: false, reason: `"${r.id}": sequence too short (${r.length} aa). Minimum is ${MIN_SEQ_LENGTH} aa.` };
            }
            if (r.length > MAX_SEQ_LENGTH) {
                return { ok: false, reason: `"${r.id}": sequence too long (${r.length} aa). Maximum is ${MAX_SEQ_LENGTH} aa.` };
            }
        }
        return { ok: true, records: recs };
    }

    // Accept a single File — read, validate, then expose parsedSequences.
    async function setFile(file) {
        selectedFile    = null;
        parsedSequences = [];
        if (!file) { renderFileList(); return; }

        if (file.size > BATCH_MAX_FILE_BYTES) {
            showNotification(
                `File exceeds maximum size (${BATCH_MAX_FILE_BYTES / 1024} KB). `
                + `Up to ${BATCH_MAX_SEQUENCES} sequences, each 85–2000 aa.`,
                'error'
            );
            renderFileList();
            return;
        }
        let text;
        try { text = await file.text(); }
        catch (err) {
            showNotification('Failed to read file: ' + err.message, 'error');
            renderFileList();
            return;
        }
        const v = validateBatchFasta(text, file.size);
        if (!v.ok) {
            showNotification(v.reason, 'error');
            renderFileList();
            return;
        }
        selectedFile    = file;
        parsedSequences = v.records;
        renderFileList();
    }

    function clearFile() {
        selectedFile = null;
        parsedSequences = [];
        renderFileList();
    }

    function renderFileList() {
        const fileList  = document.getElementById('fileList');
        const fileItems = document.getElementById('fileItems');
        const fileCount = document.getElementById('fileCountBadge');

        fileItems.innerHTML = '';

        if (!selectedFile) {
            fileCount.textContent = '0 sequences';
            fileList.style.display = 'none';
            return;
        }
        fileList.style.display = '';
        fileCount.textContent = `${parsedSequences.length} sequence${parsedSequences.length === 1 ? '' : 's'}`;

        // Header row: file summary + remove button
        const head = document.createElement('div');
        head.className = 'list-group-item d-flex justify-content-between align-items-center px-0';
        head.innerHTML = `
            <div>
                <i class="fas fa-file-alt me-2 text-primary"></i>
                <span class="font-monospace">${escapeHtml(selectedFile.name)}</span>
                <span class="text-muted small ms-2">${formatBytes(selectedFile.size)}</span>
            </div>
            <button type="button" class="btn btn-sm btn-outline-danger" id="batchRemoveFileBtn" title="Remove file">
                <i class="fas fa-times"></i>
            </button>
        `;
        head.querySelector('#batchRemoveFileBtn').addEventListener('click', clearFile);
        fileItems.appendChild(head);

        // One row per parsed sequence
        parsedSequences.forEach((r, i) => {
            const row = document.createElement('div');
            row.className = 'list-group-item d-flex justify-content-between align-items-center px-0 small';
            row.innerHTML = `
                <div>
                    <span class="badge bg-light text-dark me-2">#${i + 1}</span>
                    <span class="font-monospace">${escapeHtml(r.id)}</span>
                </div>
                <span class="text-muted">${r.length} aa</span>
            `;
            fileItems.appendChild(row);
        });
    }

    // ── Submission ────────────────────────────────────────────────────────────
    function wireSubmitButton() {
        document.getElementById('batchStartBtn').addEventListener('click', startBatchAnalysis);
    }

    async function startBatchAnalysis() {
        const email    = (document.getElementById('batchEmail').value || '').trim();
        const jobName  = (document.getElementById('batchJobName').value || '').trim();
        const startBtn = document.getElementById('batchStartBtn');

        if (!selectedFile || parsedSequences.length === 0) {
            showNotification('Please upload a FASTA file first, then click Start Batch Analysis.', 'warning');
            document.getElementById('batchUploadZone').scrollIntoView({ behavior: 'smooth', block: 'center' });
            return;
        }
        if (email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
            showNotification('Please provide a valid email address (or leave it blank).', 'error');
            return;
        }

        startBtn.disabled = true;
        startBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-2"></span>Submitting…';

        const apiBase  = window.CAS_API_BASE || '';
        const fileName = selectedFile.name;
        let submitted = 0, failed = 0;

        for (const rec of parsedSequences) {
            try {
                // Wrap at 60 chars for a canonical single-sequence FASTA
                const wrapped = rec.sequence.match(/.{1,60}/g).join('\n');
                const fastaText = `>${rec.header}\n${wrapped}\n`;

                const perSeqJobName = jobName
                    ? `${jobName} — ${rec.id}`
                    : `${fileName}: ${rec.id}`;

                const body = { fasta: fastaText, job_name: perSeqJobName };
                if (email) body.email = email;

                const resp = await fetch(`${apiBase}/api/analyze`, {
                    method:  'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body:    JSON.stringify(body),
                });
                if (!resp.ok) {
                    const err = await resp.json().catch(() => ({}));
                    throw new Error(err.detail || `Server error ${resp.status}`);
                }
                const { job_id } = await resp.json();
                saveJob({
                    job_id,
                    job_name:    perSeqJobName,
                    file_name:   fileName,
                    sequence_id: rec.id,
                    email:       email || null,
                    started_at:  Date.now(),
                    status:      'queued',
                });
                // Re-render immediately so the Queued row is visible before
                // the first poll tick — helps users see submissions land
                // incrementally during a batch instead of all at once.
                renderBatchTable();
                schedulePoll(job_id);
                submitted++;
            } catch (err) {
                showNotification(`${rec.id}: ${err.message}`, 'error');
                failed++;
            }
        }

        clearFile();
        renderBatchTable();

        startBtn.disabled = false;
        startBtn.innerHTML = '<i class="fas fa-play me-2"></i>Start Batch Analysis';

        if (submitted > 0) {
            showNotification(`Submitted ${submitted} job${submitted === 1 ? '' : 's'}` +
                             (failed ? `, ${failed} skipped` : '') + '.', 'success');
        } else if (failed > 0) {
            showNotification('No jobs submitted — see error messages above.', 'error');
        }
    }

    // ── Status polling ────────────────────────────────────────────────────────
    function schedulePoll(jobId) {
        if (pollTimers.has(jobId)) return;
        const safeRender = () => {
            // Never let a render exception break the poll loop — we still
            // want to re-schedule the next tick no matter what.
            try { renderBatchTable(); } catch (e) { console.warn('renderBatchTable failed:', e); }
        };
        const tick = async () => {
            const apiBase = window.CAS_API_BASE || '';
            let terminal = false;
            try {
                const resp = await fetch(`${apiBase}/api/status/${encodeURIComponent(jobId)}`);
                if (resp.ok) {
                    const s = await resp.json();
                    updateJobFromStatus(jobId, s);
                    terminal = TERMINAL.has(s.status);
                }
            } catch (_) { /* transient network error — try again */ }

            safeRender();
            if (terminal) {
                clearTimeout(pollTimers.get(jobId));
                pollTimers.delete(jobId);
                return;
            }
            pollTimers.set(jobId, setTimeout(tick, POLL_MS));
        };
        pollTimers.set(jobId, setTimeout(tick, 0));
    }

    // ── localStorage-backed job store ─────────────────────────────────────────
    function loadJobs() {
        try { return JSON.parse(localStorage.getItem(STORAGE_KEY) || '[]'); }
        catch (_) { return []; }
    }
    function writeJobs(jobs) {
        try { localStorage.setItem(STORAGE_KEY, JSON.stringify(jobs)); }
        catch (_) { /* quota? ignore */ }
    }
    function saveJob(job) {
        const jobs = loadJobs();
        jobs.unshift(job);
        writeJobs(jobs.slice(0, 100));
    }
    function updateJobFromStatus(jobId, statusObj) {
        const jobs = loadJobs();
        const j = jobs.find(x => x.job_id === jobId);
        if (!j) return;

        const prev = j.status;
        const next = statusObj.status;

        // Capture the moment this job actually started running (so the
        // Duration column can show time-since-running, not time-since-
        // submitted). running_started_at is set once on the first
        // queued→running transition we observe.
        if (next === 'running' && !j.running_started_at) {
            j.running_started_at = Date.now();
        }
        // Freeze the duration on the first observed terminal transition.
        if (TERMINAL.has(next) && !j.finished_at_ms) {
            j.finished_at_ms = Date.now();
        }

        j.status       = next;
        j.finished_at  = statusObj.finished_at || j.finished_at;
        j.n_sequences  = statusObj.n_sequences != null ? statusObj.n_sequences : j.n_sequences;
        j.error        = statusObj.error_msg || statusObj.error || null;
        j.progress     = statusObj.progress || '';
        writeJobs(jobs);
    }

    // ── Download Template + Help wiring ───────────────────────────────────────
    function wireTemplateAndHelpButtons() {
        const tplBtn      = document.getElementById('batchTemplateBtn');
        const modalTplBtn = document.getElementById('batchHelpDownloadBtn');
        if (tplBtn)      tplBtn.addEventListener('click', downloadTemplateFasta);
        if (modalTplBtn) modalTplBtn.addEventListener('click', downloadTemplateFasta);
    }

    function populateHelpModalTable() {
        const tbody = document.getElementById('batchHelpTemplateList');
        if (!tbody) return;
        tbody.innerHTML = '';
        TEMPLATE_FILES.forEach((t, i) => {
            // Colour swap per user preference: Cas → secondary, Non-Cas → success
            const badge = t.label === 'Cas'
                ? '<span class="badge bg-secondary">Cas</span>'
                : '<span class="badge bg-success">Non-Cas</span>';
            const tr = document.createElement('tr');
            tr.innerHTML = `
                <td class="text-muted">${i + 1}</td>
                <td>${badge}</td>
                <td class="font-monospace small">${escapeHtml(t.accession)}</td>
                <td class="text-end small">${t.sequence.length} aa</td>
            `;
            tbody.appendChild(tr);
        });
    }

    function downloadTemplateFasta() {
        // Emit a single multi-FASTA file with all 5 sequences in alternating order.
        const lines = [];
        for (const t of TEMPLATE_FILES) {
            const wrapped = t.sequence.match(/.{1,60}/g).join('\n');
            lines.push(`>${t.header}`);
            lines.push(wrapped);
        }
        const content = lines.join('\n') + '\n';
        const blob = new Blob([content], { type: 'text/plain' });
        const url  = URL.createObjectURL(blob);
        const a    = document.createElement('a');
        a.href = url;
        a.download = 'heli-cas_batch_template.fasta';
        document.body.appendChild(a); a.click(); document.body.removeChild(a);
        URL.revokeObjectURL(url);
        showNotification('Template downloaded: 1 multi-FASTA (3 Cas, 2 Non-Cas).', 'success');
    }

    function wireClearHistoryButton() {
        document.getElementById('batchClearHistoryBtn').addEventListener('click', () => {
            if (!confirm('Clear batch history from this browser? Running jobs will continue on the server but will no longer appear here.')) return;
            pollTimers.forEach(t => clearTimeout(t));
            pollTimers.clear();
            writeJobs([]);
            renderBatchTable();
        });
    }

    // ── Table rendering ───────────────────────────────────────────────────────
    function renderBatchTable() {
        const tbody = document.getElementById('batchResultsTable');
        const jobs  = loadJobs();

        if (jobs.length === 0) {
            tbody.innerHTML = `
                <tr id="batchEmptyRow">
                    <td colspan="7" class="text-center text-muted py-4">
                        No batch jobs submitted from this browser yet. Upload FASTA files above to get started.
                    </td>
                </tr>`;
            return;
        }

        tbody.innerHTML = '';
        for (const job of jobs) {
            const row = document.createElement('tr');
            row.innerHTML = renderRow(job);
            tbody.appendChild(row);
        }

        // Wire action buttons (view + per-row download dropdown items)
        tbody.querySelectorAll('[data-action="view"]').forEach(btn => {
            btn.addEventListener('click', () => viewJobDetails(btn.dataset.jobId));
        });
        tbody.querySelectorAll('[data-action="copylink"]').forEach(btn => {
            btn.addEventListener('click', () => copyJobLink(btn));
        });
        tbody.querySelectorAll('[data-action="download"]').forEach(btn => {
            btn.addEventListener('click', () => {
                downloadJobResults(btn.dataset.jobId, btn.dataset.fmt);
            });
        });

        // Re-initialise each download dropdown with Popper's `fixed` strategy
        // so the menu is positioned relative to the viewport and escapes the
        // .table-responsive / .card-body overflow clipping. Without this, the
        // menu is rendered behind the card edge.
        if (window.bootstrap && bootstrap.Dropdown) {
            tbody.querySelectorAll('[data-bs-toggle="dropdown"]').forEach(toggle => {
                const existing = bootstrap.Dropdown.getInstance(toggle);
                if (existing) existing.dispose();
                new bootstrap.Dropdown(toggle, {
                    popperConfig: (defaultConfig) => ({
                        ...defaultConfig,
                        strategy: 'fixed',
                    }),
                });
            });
        }
    }

    // Copy the job's results link (the same view-job.php link the completion e-mail uses)
    async function copyJobLink(btn) {
        const base = window.location.href.split('?')[0].replace(/[^/]*$/, '');
        const url = `${base}view-job.php?job_id=${encodeURIComponent(btn.dataset.jobId)}`;
        try {
            await navigator.clipboard.writeText(url);
            btn.innerHTML = '<i class="fas fa-check"></i>';
            showNotification('Job link copied to the clipboard.', 'success');
        } catch (_) {
            window.prompt('Copy this job link:', url);   // clipboard unavailable: let the user copy it
        }
        setTimeout(() => { btn.innerHTML = '<i class="fas fa-link"></i>'; }, 2000);
    }

    function renderRow(job) {
        const shortId   = job.job_id.slice(0, 8);
        const started   = formatStarted(job);
        const duration  = formatDuration(job);
        const completed = job.status === 'completed';
        return `
            <td class="font-monospace" title="${escapeHtml(job.job_id)}">${shortId}…</td>
            <td>${escapeHtml(job.job_name || '(unnamed)')}</td>
            <td class="small text-muted">${escapeHtml(job.file_name || '—')}</td>
            <td>${renderStatusBadge(job)}</td>
            <td class="small">${started}</td>
            <td class="small">${duration}</td>
            <td class="text-nowrap">
                <button type="button" class="btn btn-sm btn-outline-primary me-1"
                        data-action="view" data-job-id="${escapeHtml(job.job_id)}"
                        title="View results for this job">
                    <i class="fas fa-eye"></i>
                </button>
                <button type="button" class="btn btn-sm btn-outline-primary me-1"
                        data-action="copylink" data-job-id="${escapeHtml(job.job_id)}"
                        title="Copy the link to this job's results">
                    <i class="fas fa-link"></i>
                </button>
                <div class="btn-group">
                    <button type="button" class="btn btn-sm btn-outline-success dropdown-toggle"
                            data-bs-toggle="dropdown" aria-expanded="false"
                            ${completed ? '' : 'disabled'}
                            title="${completed ? 'Download results' : 'Results not ready yet'}">
                        <i class="fas fa-download"></i>
                    </button>
                    <ul class="dropdown-menu dropdown-menu-end">
                        <li><button type="button" class="dropdown-item" data-action="download" data-fmt="csv"  data-job-id="${escapeHtml(job.job_id)}"><i class="fas fa-file-csv me-2"></i>CSV</button></li>
                        <li><button type="button" class="dropdown-item" data-action="download" data-fmt="json" data-job-id="${escapeHtml(job.job_id)}"><i class="fas fa-file-code me-2"></i>JSON</button></li>
                        <li><button type="button" class="dropdown-item" data-action="download" data-fmt="pdf"  data-job-id="${escapeHtml(job.job_id)}"><i class="fas fa-file-pdf me-2"></i>PDF</button></li>
                    </ul>
                </div>
            </td>
        `;
    }

    function renderStatusBadge(job) {
        switch (job.status) {
            case 'completed': return '<span class="badge bg-success">Completed</span>';
            case 'failed':    return `<span class="badge bg-danger" title="${escapeHtml(job.error || '')}">Failed</span>`;
            case 'running':   return `<span class="badge bg-warning text-dark" title="${escapeHtml(job.progress || '')}">Running</span>`;
            case 'queued':    return `<span class="badge bg-secondary" title="${escapeHtml(job.progress || '')}">Queued</span>`;
            default:          return `<span class="badge bg-light text-dark">${escapeHtml(job.status || '—')}</span>`;
        }
    }

    // ── Eye-icon action: open the dedicated view-job page ────────────────────
    function viewJobDetails(jobId) {
        // view-job.php shows only the results section (table + chart +
        // export) with the job id displayed as a badge — no input form,
        // no batch history. Opens in a new tab.
        window.open(`view-job.php?job_id=${encodeURIComponent(jobId)}`, '_blank', 'noopener');
    }

    // ── Download dropdown actions ─────────────────────────────────────────────
    async function downloadJobResults(jobId, format) {
        const apiBase = window.CAS_API_BASE || '';
        try {
            const resp = await fetch(`${apiBase}/api/results/${encodeURIComponent(jobId)}`);
            if (!resp.ok) {
                const err = await resp.json().catch(() => ({}));
                throw new Error(err.detail || `Server error ${resp.status}`);
            }
            const data    = await resp.json();
            const results = data.results || [];
            if (results.length === 0) {
                showNotification('No per-sequence results on this job.', 'warning');
                return;
            }

            const shortId = jobId.slice(0, 8);
            const baseName = `heli-cas_${shortId}`;

            if (format === 'csv') {
                const content = generateCSV(results);
                triggerDownload(content, `${baseName}.csv`, 'text/csv');
            } else if (format === 'json') {
                const content = JSON.stringify(results, null, 2);
                triggerDownload(content, `${baseName}.json`, 'application/json');
            } else if (format === 'pdf') {
                // exportPDF() writes the PDF directly via jsPDF and toasts on success.
                exportPDF(results, `${baseName}.pdf`, data.job_name || '');
            }
        } catch (err) {
            showNotification(`Download failed: ${err.message}`, 'error');
        }
    }

    function triggerDownload(content, filename, mimeType) {
        const blob = new Blob([content], { type: mimeType });
        const url  = URL.createObjectURL(blob);
        const a    = document.createElement('a');
        a.href = url; a.download = filename;
        document.body.appendChild(a); a.click(); document.body.removeChild(a);
        URL.revokeObjectURL(url);
        showNotification(`Downloaded ${filename}`, 'success');
    }

    // ── small formatters ──────────────────────────────────────────────────────
    function formatBytes(n) {
        if (n < 1024) return `${n} B`;
        if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
        return `${(n / (1024 * 1024)).toFixed(1)} MB`;
    }
    function formatTimeAgo(ms) {
        if (!ms) return '—';
        const delta = (Date.now() - ms) / 1000;
        if (delta < 60)   return 'just now';
        if (delta < 3600) return `${Math.round(delta / 60)} min ago`;
        if (delta < 86400) return `${Math.round(delta / 3600)} h ago`;
        return new Date(ms).toLocaleString();
    }

    // Started column. For queued jobs we show "pending" — the job has
    // been submitted but hasn't started executing yet. For running and
    // terminal jobs we show how long ago the RUNNING phase began, not
    // when the row was queued, so the column matches Duration below.
    function formatStarted(job) {
        if (job.status === 'queued') {
            return '<span class="text-muted">pending</span>';
        }
        const ts = job.running_started_at || job.started_at;
        return escapeHtml(formatTimeAgo(ts));
    }

    // Duration column. Measures the time the job spent in the Running
    // state, not the total wall-clock since submission. Queued jobs
    // show em-dash. Running jobs tick forward each poll. Terminal jobs
    // freeze at the moment their terminal transition was first observed.
    function formatDuration(job) {
        if (job.status === 'queued') {
            return '<span class="text-muted">—</span>';
        }
        const start = job.running_started_at;
        if (!start) return '<span class="text-muted">—</span>';
        const end = (TERMINAL.has(job.status) && job.finished_at_ms)
            ? job.finished_at_ms
            : Date.now();
        const s = Math.max(0, Math.round((end - start) / 1000));
        if (s < 60) return `${s}s`;
        const m = Math.floor(s / 60), rem = s % 60;
        return `${m}m ${String(rem).padStart(2, '0')}s`;
    }
    function escapeHtml(s) {
        return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({
            '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
        }[c]));
    }
})();
