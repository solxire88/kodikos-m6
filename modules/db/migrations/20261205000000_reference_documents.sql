-- migrate:up
-- Reference library: general documents that belong to no cow (care guides, protocols, leaflets).
-- A reference document is a cow_document row with category 'reference' and no cow, so the
-- docs-worker, checksums and storage work unchanged.
ALTER TABLE cow_document ALTER COLUMN cow_id DROP NOT NULL;
ALTER TABLE cow_document DROP CONSTRAINT cow_document_category_check;
ALTER TABLE cow_document ADD CONSTRAINT cow_document_category_check
    CHECK (category IN ('vet_report', 'lab_result', 'insemination_certificate', 'pedigree_certificate',
                        'treatment_record', 'photo', 'other', 'reference'));
ALTER TABLE cow_document ADD CONSTRAINT cow_document_reference_has_no_cow
    CHECK ((category = 'reference') = (cow_id IS NULL));

-- The cow views keep their meaning: they show cow documents only.
CREATE OR REPLACE VIEW agent_v_cow_document AS
SELECT id AS document_id, site_id, cow_id, uploaded_at, category, document_date, language,
       filename, mime_type, extraction_status, alert_id
FROM cow_document
WHERE agent_visible AND deleted_at IS NULL AND category <> 'reference';

CREATE OR REPLACE VIEW agent_v_doc_chunk AS
SELECT ch.id AS chunk_id, ch.site_id, d.cow_id, ch.source_type, ch.source_id, ch.chunk_index,
       ch.page, ch.text, ch.ocr_confidence, ch.language, ch.tsv
FROM doc_chunk ch
JOIN cow_document d ON ch.source_type = 'document' AND d.id = ch.source_id
WHERE d.agent_visible AND d.deleted_at IS NULL AND d.category <> 'reference'
UNION ALL
SELECT ch.id, ch.site_id, n.cow_id, ch.source_type, ch.source_id, ch.chunk_index,
       ch.page, ch.text, ch.ocr_confidence, ch.language, ch.tsv
FROM doc_chunk ch
JOIN cow_note n ON ch.source_type = 'note' AND n.id = ch.source_id
WHERE n.agent_visible AND n.deleted_at IS NULL;

CREATE VIEW agent_v_reference_chunk AS
SELECT ch.id AS chunk_id, ch.site_id, ch.source_id AS document_id, d.filename, ch.chunk_index,
       ch.page, ch.text, ch.ocr_confidence, ch.language, ch.tsv
FROM doc_chunk ch
JOIN cow_document d ON ch.source_type = 'document' AND d.id = ch.source_id
WHERE d.category = 'reference' AND d.agent_visible AND d.deleted_at IS NULL;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'barn_agent_ro') THEN
        GRANT SELECT ON agent_v_reference_chunk TO barn_agent_ro;
    END IF;
END $$;

-- migrate:down
DROP VIEW IF EXISTS agent_v_reference_chunk;
DELETE FROM doc_chunk WHERE source_type = 'document'
    AND source_id IN (SELECT id FROM cow_document WHERE category = 'reference');
DELETE FROM cow_document WHERE category = 'reference';
CREATE OR REPLACE VIEW agent_v_cow_document AS
SELECT id AS document_id, site_id, cow_id, uploaded_at, category, document_date, language,
       filename, mime_type, extraction_status, alert_id
FROM cow_document
WHERE agent_visible AND deleted_at IS NULL;
CREATE OR REPLACE VIEW agent_v_doc_chunk AS
SELECT ch.id AS chunk_id, ch.site_id, d.cow_id, ch.source_type, ch.source_id, ch.chunk_index,
       ch.page, ch.text, ch.ocr_confidence, ch.language, ch.tsv
FROM doc_chunk ch
JOIN cow_document d ON ch.source_type = 'document' AND d.id = ch.source_id
WHERE d.agent_visible AND d.deleted_at IS NULL
UNION ALL
SELECT ch.id, ch.site_id, n.cow_id, ch.source_type, ch.source_id, ch.chunk_index,
       ch.page, ch.text, ch.ocr_confidence, ch.language, ch.tsv
FROM doc_chunk ch
JOIN cow_note n ON ch.source_type = 'note' AND n.id = ch.source_id
WHERE n.agent_visible AND n.deleted_at IS NULL;
ALTER TABLE cow_document DROP CONSTRAINT cow_document_reference_has_no_cow;
ALTER TABLE cow_document DROP CONSTRAINT cow_document_category_check;
ALTER TABLE cow_document ADD CONSTRAINT cow_document_category_check
    CHECK (category IN ('vet_report', 'lab_result', 'insemination_certificate', 'pedigree_certificate',
                        'treatment_record', 'photo', 'other'));
ALTER TABLE cow_document ALTER COLUMN cow_id SET NOT NULL;
