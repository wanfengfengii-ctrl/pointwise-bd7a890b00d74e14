import json
from dataclasses import asdict, dataclass

from hall_http import Problem, json_text


SCHEMA = '''CREATE TABLE IF NOT EXISTS handovers (
    shift_id TEXT PRIMARY KEY REFERENCES shifts(shift_id),
    handover_id TEXT NOT NULL UNIQUE,
    snapshot TEXT NOT NULL
)'''


@dataclass(frozen=True)
class SealedHandover:
    shift_id: str
    handover_id: str
    after_sequence: int
    through_sequence: int
    deliveries: list[dict]
    available_editions: list[dict]


def store_handover(db, snapshot):
    db.execute('INSERT INTO handovers VALUES (?, ?, ?)',
               (snapshot.shift_id, snapshot.handover_id, json_text(asdict(snapshot))))
    return snapshot


def read_handover(db, shift_id, handover_id):
    row = db.execute('SELECT snapshot FROM handovers WHERE shift_id = ? AND handover_id = ?',
                     (shift_id, handover_id)).fetchone()
    if row is None:
        raise Problem(404, 'handover_missing', 'No sealed handover with this shift and number')
    return SealedHandover(**json.loads(row['snapshot']))
