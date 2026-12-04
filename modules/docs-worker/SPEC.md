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

- [ ] Pending documents are claimed with `FOR UPDATE SKIP LOCKED`; two workers never process the same document.
- [ ] Text PDFs are read directly; scans and photos go through Tesseract (`ara+eng`) with a confidence score per chunk.
- [ ] Failures set `extraction_status='failed'` with an error and never block the queue.
- [ ] Weekly checksum job flags files whose SHA-256 no longer matches.

## Task checklist

Tiers follow brief §5: **Must** (MVP), **Should** (after Musts are stable), **Cut** (drop first under time pressure, in the brief's cut order).

- [ ] (Must) Queue: poll + `LISTEN document_pending`, claim with `SKIP LOCKED`, status transitions
- [ ] (Must) Plain text and text-PDF extraction (pdftotext), chunking with page numbers
- [ ] (Must) Chunk notes too (`source_type='note'`) so search covers both
- [ ] (Should) OCR for scans and photos with Tesseract Arabic + English and confidence
- [ ] (Should) Weekly checksum verification job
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

- [ ] `make test MODULE=docs-worker` and `make lint` green
- [ ] Contracts untouched, or changed only via the contract change procedure (`docs/contracts/README.md`)
- [ ] README (maturity badge) and this SPEC (task checklist) updated
- [ ] Fixtures committed under `fixtures/`
- [ ] `docs/plan/BOARD.md` row updated (status, branch/PR, date)
- [ ] Known gaps listed below

### Known gaps

- Skeleton only: no business logic yet.
