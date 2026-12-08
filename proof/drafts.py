import json
from dataclasses import asdict, dataclass

from hall_http import Problem, json_text
from media.clips import ClipReference
from proof.sequence import SequenceEntry, preview_sequence, resolve_sequence


SCHEMA = '''CREATE TABLE IF NOT EXISTS proof_revisions (
    proof_id TEXT NOT NULL,
    revision TEXT NOT NULL,
    sequence TEXT NOT NULL,
    PRIMARY KEY (proof_id, revision)
)'''
HEAD_SCHEMA = '''CREATE TABLE IF NOT EXISTS proof_heads (
    proof_id TEXT PRIMARY KEY,
    revision TEXT NOT NULL,
    FOREIGN KEY (proof_id, revision) REFERENCES proof_revisions(proof_id, revision)
)'''


@dataclass(frozen=True)
class ProofRevision:
    proof_id: str
    revision: str
    entries: tuple[SequenceEntry, ...]

    def manifest(self):
        return [asdict(entry.reference) for entry in self.entries]


def current_revision(db, proof_id):
    row = db.execute('SELECT revision FROM proof_heads WHERE proof_id = ?', (proof_id,)).fetchone()
    return row['revision'] if row is not None else None


def get_revision(db, proof_id, revision):
    row = db.execute('SELECT sequence FROM proof_revisions WHERE proof_id = ? AND revision = ?',
                     (proof_id, revision)).fetchone()
    if row is None:
        raise Problem(404, 'revision_missing', f'Proof {proof_id}/{revision} does not exist')
    entries = tuple(SequenceEntry(position, ClipReference(**item))
                    for position, item in enumerate(json.loads(row['sequence']), 1))
    return ProofRevision(proof_id, revision, entries)


def _store(db, proof_id, revision, entries):
    preview_sequence(db, entries)
    result = ProofRevision(proof_id, revision, entries)
    db.execute('INSERT INTO proof_revisions VALUES (?, ?, ?)',
               (proof_id, revision, json_text(result.manifest())))
    db.execute('INSERT INTO proof_heads VALUES (?, ?) '
               'ON CONFLICT(proof_id) DO UPDATE SET revision = excluded.revision', (proof_id, revision))
    return result


def save_revision(db, proof_id, revision, references):
    entries = resolve_sequence(db, references)
    head = current_revision(db, proof_id)
    if head is None:
        return _store(db, proof_id, revision, entries)
    if head == revision:
        result = get_revision(db, proof_id, revision)
        if result.entries == entries:
            return result
    raise Problem(409, 'proof_exists', 'Use an explicit edit to create a new revision')


def revise_sequence(db, proof_id, previous, revision, references):
    get_revision(db, proof_id, previous)
    if current_revision(db, proof_id) != previous:
        raise Problem(409, 'stale_revision', 'The proof has moved to a different revision')
    if db.execute('SELECT 1 FROM proof_revisions WHERE proof_id = ? AND revision = ?',
                  (proof_id, revision)).fetchone():
        raise Problem(409, 'revision_conflict', 'The new revision ID is already in use')
    return _store(db, proof_id, revision, resolve_sequence(db, references))
