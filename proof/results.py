from dataclasses import dataclass

from hall_http import Problem


SCHEMA = '''CREATE TABLE IF NOT EXISTS proof_results (
    proof_id TEXT NOT NULL,
    revision TEXT NOT NULL,
    basis TEXT NOT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('approved', 'rejected')),
    PRIMARY KEY (proof_id, revision),
    FOREIGN KEY (proof_id, revision) REFERENCES proof_revisions(proof_id, revision)
)'''


@dataclass(frozen=True)
class ReviewResult:
    proof_id: str
    revision: str
    basis: str
    decision: str


def get_review_result(db, proof_id, revision):
    row = db.execute('SELECT * FROM proof_results WHERE proof_id = ? AND revision = ?',
                     (proof_id, revision)).fetchone()
    return ReviewResult(**dict(row)) if row else None


def store_review_result(db, result):
    earlier = get_review_result(db, result.proof_id, result.revision)
    if earlier is None:
        db.execute('INSERT INTO proof_results VALUES (?, ?, ?, ?)',
                   (result.proof_id, result.revision, result.basis, result.decision))
    elif earlier != result:
        raise Problem(409, 'review_conflict', 'The revision already has a different review result')
    return result
