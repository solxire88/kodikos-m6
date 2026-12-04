# docs-worker — spec

Traces to `docs/brief/00-brief.md`: §4.2 (making documents readable by agents, controls), §2 backup (checksums).

## Purpose

Document text extraction (pdftotext, Tesseract Arabic + English), chunking, full-text vectors and a weekly checksum job; polls pending documents with `SKIP LOCKED`.

## Brief §5 features this module serves

| Tier | Feature (brief §5) |
| --- | --- |
| Should | Text extraction and search across a cow's documents (OCR in Arabic and English) |
| Must | Per-cow notes and document upload (PDF, photo) on one timeline with alerts |

## Acceptance criteria

- [x] Pending documents are claimed with `FOR UPDATE SKIP LOCKED`; two workers never process the same document.
- [x] Text PDFs are read directly; scans and photos go through Tesseract (`ara+eng`) with a confidence score per chunk. Tested on generated English images and scanned PDFs; Arabic scans are not tested
- [x] Failures set `extraction_status='failed'` with an error and never block the queue.
- [x] Weekly checksum job flags files whose SHA-256 no longer matches.

## Task checklist

Tiers follow brief §5: **Must** (MVP), **Should** (after Musts are stable), **Cut** (drop first under time pressure, in the brief's cut order).

- [x] (Must) Queue: poll + `LISTEN document_pending`, claim with `SKIP LOCKED`, status transitions
- [x] (Must) Plain text and text-PDF extraction (pdftotext), chunking with page numbers
- [x] (Must) Chunk notes too (`source_type='note'`) so search covers both
- [x] (Should) OCR for scans and photos with Tesseract Arabic + English and confidence
- [x] (Should) Weekly checksum verification job
- [ ] (Cut) pgvector embeddings (pilot, after Arabic quality test)
- [ ] (Cut) ClamAV scan (pilot)

## Standalone dev mode

Sample PDFs, images and text files live in `fixtures/`; extraction functions are tested on them without a DB. Queue tests use `migrated_database`.

## Definition of done

- Every Must task checked and every acceptance criterion met.
- `make test MODULE=docs-worker` and `make lint` green locally and in CI.
- Contract tests cover every contract listed in `CONTRACTS.md`.
- README maturity badge set to `ready for integration`.

## Handoff checklist

- [x] `make test MODULE=docs-worker` and `make lint` green
- [x] Contracts untouched, or changed only via the contract change procedure (`docs/contracts/README.md`)
- [x] README (maturity badge) and this SPEC (task checklist) updated
- [x] Fixtures committed under `fixtures/`
- [x] `docs/plan/BOARD.md` row updated (status, branch/PR, date)
- [x] Known gaps listed below

### Known gaps

- **Reference documents** (category `reference`, no cow; contract #49) go through the same extraction and chunking as cow documents; the worker never read `cow_id`, so no change was needed, only a test (`test_reference_samples.py`) that a document with no cow is indexed into `agent_v_reference_chunk`. `--load-samples API_URL` uploads the ten sample guides in `samples/reference/` through `POST /reference-documents` (admin login from `SAMPLES_USERNAME`/`SAMPLES_PASSWORD`). The sample texts are plain simulated guides written for this project; the Arabic was written without a native reviewer and should be reviewed (brief: translations are reviewed by a native speaker).
- **OCR is built, Arabic is unproven.** Scans and photos (JPEG, PNG, WebP) and PDFs with no text layer go through Tesseract (`TESSERACT_LANGS`, default `ara+eng`; PDFs are rendered at 200 dpi with `pdftoppm`, at most 50 pages, else `extraction.too_long`). Each chunk stores `ocr_confidence` (mean word confidence). The tests used English images because the dev machine has no Arabic data; the Dockerfile installs `tesseract-ocr-ara`. Arabic handwriting and poor scans will read badly, as the brief warns: the confidence is there so staff can check the text. A missing language file gives `extraction.ocr_language_missing`. `OCR=off` keeps the old behaviour (`skipped`, `extraction.needs_ocr`). WebP depends on the Tesseract build.
- **Weekly checksum job.** On start and then every 7 days the worker re-hashes documents not verified within 7 days (200 per pass). A match stamps `checksum_verified_at`; a mismatch or a missing file sets `failed` with `extraction.checksum_mismatch` or `extraction.file_missing` (the worker role may not touch other columns). It does not alert anyone yet: the status shows only in the document row.
- **Health heartbeat** is published only when `MQTT_HOST` is set: retained every 30 s to `barn/{site}/health/docs-worker/v1` with checks `db`, `queue_pending`, `ocr`, and a `down` last-will. The key `health.docs_worker.ocr_missing` is not in the web catalog yet.
- **Chunks of deleted notes and documents are kept.** `agent_v_doc_chunk` already hides them.
- **Error values are message keys** (`extraction.ocr_failed`, `extraction.ocr_language_missing`, `extraction.too_long`, `extraction.file_missing`, `extraction.checksum_mismatch`, `extraction.pdf_unreadable`, `extraction.timeout`, `extraction.tool_missing`, `extraction.needs_ocr`, `extraction.deleted`, `extraction.empty`, `extraction.internal`). `failed` documents are not retried automatically: set them back to `pending` to retry.
- **Claims and note locks.** A claim left in `processing` for 15 minutes is taken over, and the first worker's late result is dropped. Notes are chunked under a per-note advisory lock, because the role has no UPDATE on `cow_note` and so cannot use `FOR UPDATE`.
- **Windows dev:** Git for Windows ships `pdftotext` in `mingw64/bin`. Set `PDFTOTEXT` if it is not on PATH. The DB tests need `TEST_DATABASE_URL`.
