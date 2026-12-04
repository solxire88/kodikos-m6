# docs-worker

![maturity](https://img.shields.io/badge/maturity-skeleton-lightgrey)

> Maturity values: `skeleton` → `in progress` → `ready for integration` → `done`. Update this badge together with `docs/plan/BOARD.md`.

Document text extraction (pdftotext, Tesseract Arabic + English), chunking, full-text vectors and a weekly checksum job; polls pending documents with `SKIP LOCKED`.

| | |
| --- | --- |
| Brief | §4.2 (making documents readable by agents, controls), §2 backup (checksums) |
| Wave | 1 |
| Owns | `modules/docs-worker/` |
| Consumes | `cow_document` (`extraction_status='pending'`), `cow_note`, document files on disk |
| Produces | `doc_chunk` rows, `cow_document.extraction_status` |

Details: [`SPEC.md`](SPEC.md) · [`CONTRACTS.md`](CONTRACTS.md) · [`AGENTS.md`](AGENTS.md)

## Run standalone

```bash
make -C modules/docs-worker install    # uv sync
make -C modules/docs-worker run        # starts, logs version, exits (skeleton)
make test MODULE=docs-worker           # from the repo root
```

No other module needs to be running. See `SPEC.md` → *Standalone dev mode*.
