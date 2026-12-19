-- Chạy trong database haui_admissions sau db/schema.sql.
BEGIN;

CREATE TABLE IF NOT EXISTS haui_admissions.admission_cutoffs (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    program_id INTEGER NOT NULL REFERENCES haui_admissions.programs (id),
    admission_year SMALLINT NOT NULL CHECK (admission_year BETWEEN 2000 AND 9999),
    round_code VARCHAR(20) NOT NULL CHECK (btrim(round_code) <> ''),
    method_code VARCHAR(20) NOT NULL CHECK (btrim(method_code) <> ''),
    cutoff_kind VARCHAR(20) NOT NULL
        CHECK (cutoff_kind IN ('FINAL', 'ENTRY_THRESHOLD', 'EARLY_ELIGIBILITY')),
    score_basis VARCHAR(20) NOT NULL
        CHECK (score_basis IN ('ADMISSION', 'HSA_RAW', 'TSA_RAW')),
    subject_group VARCHAR(12) NOT NULL DEFAULT 'ALL' CHECK (btrim(subject_group) <> ''),
    score NUMERIC(6, 2) NOT NULL,
    score_scale NUMERIC(6, 2) NOT NULL,
    tie_breaker TEXT,
    source_url TEXT NOT NULL CHECK (source_url ~ '^https?://[^/[:space:]]+'),
    source_section TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT admission_cutoffs_score_range CHECK (score_scale > 0 AND score BETWEEN 0 AND score_scale),
    CONSTRAINT admission_cutoffs_key UNIQUE
        (program_id, admission_year, round_code, method_code, cutoff_kind, score_basis, subject_group)
);

ALTER TABLE haui_admissions.admission_cutoffs
    ADD COLUMN IF NOT EXISTS applicable_groups VARCHAR(12)[]
        CHECK (applicable_groups IS NULL OR (subject_group = 'ALL' AND cardinality(applicable_groups) > 0)),
    ADD COLUMN IF NOT EXISTS published_program_name VARCHAR(255);

COMMIT;
