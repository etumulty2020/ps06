PRAGMA foreign_keys = ON;
CREATE TABLE ingredients (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT,
    description TEXT,
    source_url TEXT
);
CREATE TABLE aliases (
    term TEXT PRIMARY KEY,
    ingredient_id TEXT NOT NULL REFERENCES ingredients(id),
    approval_basis TEXT NOT NULL
);
-- Label-to-reference bindings identify sourced guidance, not equivalence.
-- For example, fresh and frozen salmon can share guidance without being aliases.
CREATE TABLE reference_terms (
    term TEXT PRIMARY KEY,
    reference_id TEXT NOT NULL
);
