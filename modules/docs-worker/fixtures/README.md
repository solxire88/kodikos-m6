# fixtures

Committed test data for this module. Simulated only (`source: sim`), no real farm or personal data.

| File | Used for |
| --- | --- |
| `vet_report_sim.pdf` | two-page text PDF (page numbers on chunks) |
| `blank_scan_sim.pdf` | PDF with no text layer (`extraction.needs_ocr`) |
| `lab_result_ar_sim.txt` | Arabic plain text (language detection) |

Regenerate with `python fixtures/make_fixtures.py`.
