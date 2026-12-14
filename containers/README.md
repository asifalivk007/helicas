# Third-party tools and databases

HELI-Cas runs its third-party tools in two Apptainer (Singularity) images. The images, the databases and SPINE-X are not distributed
here because of their size and their own licenses. This page lists what has to be where. All paths are relative to the root
of the repository (or to the folder given with `--base_dir`).

## Expected files

| Path | Contents |
|---|---|
| `containers/major_tools.sif` | BLAST+, PSIPRED, ProFeatX, iFeature and Perl (below) |
| `containers/fldpnn.sif` | flDPnn |
| `fldpnn_work/` | clone of the flDPnn repository |
| `spineXpublic/` | SPINE-X (`spX.pl` and its folders) |
| `blastdb/uniref50.fasta` and its BLAST index | UniRef50 |
| `hmm_databases/Pfam-A.hmm` | Pfam-A |
| `hmm_databases/PGAP_combined.hmm` | all PGAP HMMs in one file |

## `major_tools.sif`

Build an image (for example from Ubuntu) that contains the following programs at exactly these paths; `app/cas_feature_extract.py` calls
them there. The folders `blastdb/` and `spineXpublic/` are mounted into it at run time.

| Tool | Version | Path in the image | Source | License |
|---|---|---|---|---|
| PSI-BLAST (BLAST+) | 2.15.0 | `psiblast` on the `PATH` | https://ftp.ncbi.nlm.nih.gov/blast/executables/blast+/2.15.0/ | public domain |
| PSIPRED | see source | `/opt/psipred/bin/runpsipredplus` | https://github.com/psipred/psipred | GPL-3.0 |
| ProFeatX | see source | `/opt/profeatx/profeatx` | https://github.com/usubioinfo/profeatx | MIT |
| iFeature | see source | `/opt/iFeature/iFeature.py` | https://github.com/Superzchen/iFeature | none stated |
| Perl, Python 3 with NumPy | any | on the `PATH` | Linux distribution | |

| Mounted folder | Path in the image |
|---|---|
| `blastdb/` | `/opt/psipred/blastdb` |
| `spineXpublic/` | `/app/spineXpublic` |

The image used for the article has the SHA-256 checksum
`63007ac1affd43726ecf0272d24c2872273c06411f773e7b2574ecc04c4ee9a2` (also in `model/metadata.json`). An image that you build yourself has
another checksum; check it with the examples below.

## flDPnn

The authors' Docker image and repository:

```bash
apptainer build containers/fldpnn.sif docker://sinaghadermarzi/fldpnn
git clone https://gitlab.com/sina.ghadermarzi/fldpnn fldpnn_work
git -C fldpnn_work checkout 8ab3b1dbee8a600fc12fa11cd149932033b05084
```

Clone the repository on a Linux file system. It contains a file `programs/fMoRFpred/iupred` next to a folder `IUPRED`; on a file system
that ignores case (Windows, macOS) the file is lost, and every flDPnn run fails. To restore it:
`git -C fldpnn_work checkout -- programs/fMoRFpred/iupred`.

flDPnn also has a web server and a Docker repository: https://gitlab.com/sina.ghadermarzi/fldpnn_docker.

## SPINE-X

Download it from the authors' page (http://sparks-lab.org/downloads/) and unpack it as `spineXpublic/`. Its license covers the user's
own research and does not allow redistribution.

## Databases

| Database | Version used | Source |
|---|---|---|
| UniRef50 | release 2026_01 | https://ftp.uniprot.org/pub/databases/uniprot/previous_releases/release-2026_01/uniref/ |
| Pfam-A | 38.1 | https://ftp.ebi.ac.uk/pub/databases/Pfam/releases/Pfam38.1/ |
| PGAP HMMs | 19.0 | https://ftp.ncbi.nlm.nih.gov/hmm/19.0/hmm_PGAP.HMM.tgz |

```bash
# UniRef50: unpack the FASTA file of the release as blastdb/uniref50.fasta, then
makeblastdb -in blastdb/uniref50.fasta -dbtype prot

# Pfam-A
gunzip -c Pfam-A.hmm.gz > hmm_databases/Pfam-A.hmm

# PGAP: join the single HMM files
mkdir pgap && tar xzf hmm_PGAP.HMM.tgz -C pgap
find pgap -type f -iname '*.hmm' | sort | xargs cat > hmm_databases/PGAP_combined.hmm
```

## Check the installation

```bash
python app/predict_from_fasta.py examples/example_1.fasta --output example_1.tsv --threads 8
python app/predict_from_fasta.py examples/example_2.fasta --output example_2.tsv --threads 16
```

The results should match [`examples/README.md`](../examples/README.md) within about 0.001. A larger difference points to another tool or
database version.
