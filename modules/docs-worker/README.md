# docs-worker

![maturity](https://img.shields.io/badge/maturity-ready%20for%20integration-green)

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
DATABASE_URL=... DOCUMENT_STORE=... make -C modules/docs-worker run   # drains the queue, then waits for NOTIFY
uv run barn-docs-worker --once         # drain once and exit
make test MODULE=docs-worker           # from the repo root
```

No other module needs to be running. See `SPEC.md` → *Standalone dev mode*.

## Sample reference library

`samples/reference/` holds ten short care guides (five topics, English and Arabic): lameness, fever, heat, calving, udder. They are simulated, say so, describe signs and what to look at, always send the reader to a veterinarian, and give no doses or drug names (a test enforces this). Load them into a running stack through the API, as an admin:

```bash
SAMPLES_USERNAME=admin SAMPLES_PASSWORD=... uv run barn-docs-worker --load-samples http://localhost:8000
```

Safe to repeat: files already in the library are skipped. The worker then extracts and indexes them like any document.
