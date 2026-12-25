-- `uncertain`: sent, or perhaps sent, and customs gave no clear answer. A person tries again with the same number.
ALTER TABLE batches DROP CONSTRAINT batches_status_check, ADD CONSTRAINT batches_status_check CHECK (status IN
    ('extracting', 'needs_review', 'approved', 'submitting', 'uncertain', 'accepted', 'rejected', 'failed'));

-- queued: customs cannot have it. received: customs confirmed that it has it, the result is still open.
ALTER TABLE submissions
    DROP CONSTRAINT submissions_status_check,
    ADD CONSTRAINT submissions_status_check CHECK (status IN
        ('queued', 'uncertain', 'received', 'accepted', 'rejected', 'failed')),
    ALTER COLUMN payload DROP NOT NULL,  -- refused before a payload could be built
    ADD COLUMN calls integer NOT NULL DEFAULT 0,  -- how often customs was called; the sends come before the questions
    ADD COLUMN calls_left integer NOT NULL DEFAULT 0;  -- until a person has to decide
