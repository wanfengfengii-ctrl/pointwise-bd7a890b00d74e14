import json
from dataclasses import dataclass

from hall_http import Problem, json_text
from media.clips import ClipReference


SCHEMA = '''CREATE TABLE IF NOT EXISTS editions (
    edition_id TEXT PRIMARY KEY,
    proof_id TEXT NOT NULL,
    revision TEXT NOT NULL,
    basis TEXT NOT NULL,
    clips TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('published', 'pending', 'withdrawn')),
    withdrawal_id TEXT UNIQUE,
    conclusion TEXT,
    FOREIGN KEY (proof_id, revision) REFERENCES proof_revisions(proof_id, revision)
)'''


@dataclass(frozen=True)
class Edition:
    edition_id: str
    proof_id: str
    revision: str
    basis: str
    clips: tuple[ClipReference, ...]
    state: str
    withdrawal_id: str | None
    conclusion: dict | None


@dataclass(frozen=True)
class WithdrawalRecord:
    edition_id: str
    withdrawal_id: str
    state: str
    conclusion: dict | None


def _edition(row):
    values = dict(row)
    values['clips'] = tuple(ClipReference(**clip) for clip in json.loads(values['clips']))
    if values['conclusion'] is not None:
        values['conclusion'] = json.loads(values['conclusion'])
    return Edition(**values)


def get_edition(db, edition_id):
    row = db.execute('SELECT * FROM editions WHERE edition_id = ?', (edition_id,)).fetchone()
    if row is None:
        raise Problem(404, 'edition_missing', f'Edition {edition_id} does not exist')
    return _edition(row)


def iter_editions(db):
    return (_edition(row) for row in db.execute('SELECT * FROM editions ORDER BY edition_id'))


def create_edition(db, edition_id, draft, basis):
    if db.execute('SELECT 1 FROM editions WHERE edition_id = ?', (edition_id,)).fetchone():
        raise Problem(409, 'edition_exists', 'Edition ID already exists')
    db.execute('INSERT INTO editions VALUES (?, ?, ?, ?, ?, ?, NULL, NULL)',
               (edition_id, draft.proof_id, draft.revision, basis, json_text(draft.manifest()), 'published'))
    return get_edition(db, edition_id)


def withdrawal_record(edition):
    return WithdrawalRecord(edition.edition_id, edition.withdrawal_id, edition.state, edition.conclusion)


def record_withdrawal_pending(db, edition_id, withdrawal_id):
    edition = get_edition(db, edition_id)
    if edition.withdrawal_id == withdrawal_id:
        return withdrawal_record(edition)
    other = db.execute('SELECT 1 FROM editions WHERE withdrawal_id = ?', (withdrawal_id,)).fetchone()
    if edition.withdrawal_id is not None or other:
        raise Problem(409, 'withdrawal_conflict', 'Withdrawal number or edition already has a different binding')
    db.execute('UPDATE editions SET state = ?, withdrawal_id = ? WHERE edition_id = ?',
               ('pending', withdrawal_id, edition_id))
    return withdrawal_record(get_edition(db, edition_id))


def record_withdrawn(db, edition_id, withdrawal_id, conclusion):
    edition = get_edition(db, edition_id)
    if edition.withdrawal_id != withdrawal_id:
        raise Problem(409, 'withdrawal_conflict', 'Withdrawal number does not match the edition')
    if edition.state == 'pending':
        db.execute('UPDATE editions SET state = ?, conclusion = ? WHERE edition_id = ?',
                   ('withdrawn', json_text(conclusion), edition_id))
    return withdrawal_record(get_edition(db, edition_id))
