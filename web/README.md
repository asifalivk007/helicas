# HELI-Cas web server

Web interface of **HELI-Cas** (**H**igh-dimensional **E**nsemble **L**earning for
**I**dentification of **Cas** proteins), a binary classifier that predicts whether a protein
sequence is a CRISPR-associated (Cas) protein.

Developed by **ICAR-IASRI**, New Delhi and **ICAR-IARI**, New Delhi.

🔗 **Live:** https://heli-cas.abrl.in/

---

## What it does

- **One protein per job** (FASTA, 85–2,000 residues); batch files are split into one job per sequence
- **75,208 features** from four sources: ProFeatX/iFeature sequence, PSI-BLAST profile,
  predicted-structure and disorder descriptors; physicochemical properties; Pfam and PGAP HMM
  domain scores; phmmer similarity to known Cas proteins
- **Five CatBoost fold models**, each with its own 36–55 features selected inside
  cross-validation; a protein is called Cas when at least three vote Cas
- **Output:** the call, the mean probability and the fold agreement (0–5), exportable as
  CSV, JSON or a PDF report; every job has a link to its results, optionally e-mailed
- **Performance:** MCC 0.897 ± 0.051 in 5-fold cross-validation; MCC 0.953 on the
  independent benchmarks D1 (N = 206) and D2 (N = 126), with no Cas protein missed

## How it is served

```
Browser ──HTTPS──> web server (this folder: PHP pages + job queue API)
                     backend.php   public API: submit, status, results, health
                     worker.php    compute-worker API (shared token)
                        ▲
                        │ outbound HTTPS polling; the compute machine opens no ports
Compute server:  helicas_worker.py  →  prediction pipeline (feature extraction + model)
```

The job queue, worker token and e-mail settings live in a bridge folder **outside the web
root** (`../helicas_bridge/`, or the path in the `HELICAS_BRIDGE_DIR` environment variable).
The bridge library, the compute worker and the deployment guide are in
[`../bridge/`](../bridge/README.md).

## Layout

| Path | Contents |
|---|---|
| `index.php`, `analysis.php`, `batch-analysis.php`, `documentation.php`, `about.php`, `team.php`, `contact.php`, `view-job.php` | Pages (shared `header.php` / `footer.php`, sections in `*-section.php`) |
| `backend.php` | Public JSON API used by the pages |
| `worker.php` | API for the compute worker (token-protected) |
| `globe-data.php` | Visitor data for the footer globe (self-hosted Umami analytics) |
| `js/`, `css/`, `images/` | Front-end code and assets |
| `others/ICAR_Data_Use_Licence.pdf` | ICAR Data Use Licence |
| `.htaccess`, `robots.txt`, `sitemap.xml` | Server and crawler configuration |

Plain PHP includes and vanilla JavaScript (Bootstrap 5, Font Awesome, Chart.js, globe.gl);
no framework and no build step.

The libraries and fonts are served from `js/vendor/` and `css/vendor/`, not from a CDN; their licenses are in
`js/vendor/licenses/`. The country outlines (`js/vendor/countries.geojson`) are Natural Earth data (public domain).

## Deployment notes

- Copy the files to the web root; put the bridge folder one level above it and create
  `config.php` (and, for the visitor globe, `umami_config.php`) there from the `*.example.php`
  templates. **Never commit either file.**
- `.htaccess` applies on Apache/LiteSpeed hosts; on Caddy use the equivalent rules in
  `../bridge/README.md`.
- The Umami analytics tag in `header.php` and the share link in `footer.php` are placeholders.

## Citation

See the [main README](../README.md#citation).

## License

The code is released under the [MIT License](../LICENSE).
Copyright (c) 2026 ICAR-IASRI, New Delhi and ICAR-IARI, New Delhi.

Data made available through the platform is subject to the ICAR Data Use Licence
([`others/ICAR_Data_Use_Licence.pdf`](others/ICAR_Data_Use_Licence.pdf)). Third-party tools
used by the prediction pipeline (PSI-BLAST, SPINE-X, PSIPRED, flDPnn, HMMER/pyhmmer, Pfam,
NCBI PGAP HMMs, ProFeatX, iFeature, CatBoost and others) remain under their own licenses.
Predictions are computational and do not replace experimental validation.
