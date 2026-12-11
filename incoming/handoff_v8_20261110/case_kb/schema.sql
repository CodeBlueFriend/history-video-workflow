PRAGMA foreign_keys = ON;
PRAGMA user_version = 1;

CREATE TABLE metadata (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE cases (
    case_id TEXT PRIMARY KEY,
    seed_id TEXT UNIQUE,
    title TEXT NOT NULL,
    era TEXT NOT NULL,
    period TEXT NOT NULL,
    region TEXT NOT NULL,
    case_type TEXT NOT NULL,
    evidence_grade TEXT NOT NULL CHECK (evidence_grade IN
        ('DOCUMENTED_CASE', 'HISTORICAL_TEXT_ACCOUNT', 'CASE_COLLECTION_ACCOUNT')),
    overview TEXT NOT NULL,
    outcome TEXT NOT NULL,
    narrative_hook TEXT NOT NULL,
    length_note TEXT NOT NULL
);

CREATE TABLE case_aliases (
    case_id TEXT NOT NULL REFERENCES cases,
    alias TEXT NOT NULL,
    PRIMARY KEY (case_id, alias)
);

CREATE TABLE people (
    case_id TEXT NOT NULL REFERENCES cases,
    position INTEGER NOT NULL,
    name TEXT NOT NULL,
    role TEXT NOT NULL,
    note TEXT NOT NULL,
    PRIMARY KEY (case_id, position)
);

CREATE TABLE open_questions (
    case_id TEXT NOT NULL REFERENCES cases,
    position INTEGER NOT NULL,
    question TEXT NOT NULL,
    PRIMARY KEY (case_id, position)
);

CREATE TABLE sources (
    case_id TEXT NOT NULL REFERENCES cases,
    source_id TEXT NOT NULL,
    title TEXT NOT NULL,
    publisher TEXT NOT NULL,
    url TEXT NOT NULL,
    locator TEXT NOT NULL,
    origin_group TEXT NOT NULL,
    access TEXT NOT NULL CHECK (access IN ('OPENED_FULL', 'OPENED_EXCERPT', 'ABSTRACT_ONLY')),
    PRIMARY KEY (case_id, source_id)
);

CREATE TABLE claims (
    case_id TEXT NOT NULL REFERENCES cases,
    claim_id TEXT NOT NULL,
    text TEXT NOT NULL,
    certainty TEXT NOT NULL CHECK (certainty IN ('CORROBORATED', 'ATTESTED', 'DISPUTED', 'UNVERIFIED')),
    speech_limit TEXT NOT NULL,
    PRIMARY KEY (case_id, claim_id)
);

CREATE TABLE claim_sources (
    case_id TEXT NOT NULL,
    claim_id TEXT NOT NULL,
    source_id TEXT NOT NULL,
    locator TEXT NOT NULL,
    stance TEXT NOT NULL CHECK (stance IN ('SUPPORTS', 'CONTRADICTS', 'CONTEXT_ONLY')),
    PRIMARY KEY (case_id, claim_id, source_id, locator, stance),
    FOREIGN KEY (case_id, claim_id) REFERENCES claims,
    FOREIGN KEY (case_id, source_id) REFERENCES sources
);

CREATE TABLE events (
    case_id TEXT NOT NULL REFERENCES cases,
    position INTEGER NOT NULL,
    time_label TEXT NOT NULL,
    event TEXT NOT NULL,
    PRIMARY KEY (case_id, position)
);

CREATE TABLE event_claims (
    case_id TEXT NOT NULL,
    position INTEGER NOT NULL,
    claim_id TEXT NOT NULL,
    PRIMARY KEY (case_id, position, claim_id),
    FOREIGN KEY (case_id, position) REFERENCES events,
    FOREIGN KEY (case_id, claim_id) REFERENCES claims
);

CREATE INDEX case_filter ON cases (evidence_grade, era, case_type);
CREATE INDEX case_people ON people (name);
