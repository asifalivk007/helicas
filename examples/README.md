# Examples

```bash
python app/predict_from_fasta.py examples/example_1.fasta --output example_1.tsv --threads 8
python app/predict_from_fasta.py examples/example_2.fasta --output example_2.tsv --threads 16
```

Expected results:

| File | Sequence | Prediction | Probability | Fold votes |
|---|---|---|---|---|
| `example_1.fasta` | CAS2_METRM (D3E4V5) | Cas | 0.9875 | 5 |
| `example_2.fasta` | CAS9_FRATN (A0Q5Y3) | Cas | 0.9779 | 5 |
| `example_2.fasta` | CS13A_LACNK (P0DPB7) | Cas | 0.9899 | 5 |
| `example_2.fasta` | GLTB2_ARATH (Q9T0P4) | Non-Cas | 0.0053 | 0 |
| `example_2.fasta` | NCOA1_HUMAN (Q15788) | Non-Cas | 0.0087 | 0 |

With 8 threads, `example_1.fasta` takes two to three minutes; `example_2.fasta` has four long proteins and takes about half an hour with 16 threads.

All five proteins belong to the training set. The examples check the installation, not the accuracy of the method.
