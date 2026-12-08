from dataclasses import dataclass

from hall_http import Problem


SCHEMA = '''CREATE TABLE IF NOT EXISTS shifts (
    shift_id TEXT PRIMARY KEY,
    after_sequence INTEGER NOT NULL,
    through_sequence INTEGER,
    handover_id TEXT UNIQUE
)'''


@dataclass(frozen=True)
class ShiftRecord:
    shift_id: str
    after_sequence: int
    through_sequence: int | None
    handover_id: str | None


def get_shift(db, shift_id):
    row = db.execute('SELECT * FROM shifts WHERE shift_id = ?', (shift_id,)).fetchone()
    if row is None:
        raise Problem(404, 'shift_missing', f'Shift {shift_id} does not exist')
    return ShiftRecord(**dict(row))


def open_shift(db, shift_id, after):
    db.execute('INSERT OR IGNORE INTO shifts VALUES (?, ?, NULL, NULL)', (shift_id, after))
    return get_shift(db, shift_id)


def seal_shift(db, shift_id, handover_id, through):
    shift = get_shift(db, shift_id)
    if shift.handover_id is not None:
        if shift.handover_id == handover_id and shift.through_sequence == through:
            return shift
        raise Problem(409, 'shift_sealed', 'Shift already has a sealed handover')
    if through < shift.after_sequence:
        raise Problem(202, 'delivery_range_pending', 'Delivery watermark is before the shift start')
    if db.execute('SELECT 1 FROM shifts WHERE handover_id = ?', (handover_id,)).fetchone():
        raise Problem(409, 'handover_conflict', 'Handover number already belongs to another shift')
    db.execute('UPDATE shifts SET through_sequence = ?, handover_id = ? WHERE shift_id = ?',
               (through, handover_id, shift_id))
    return get_shift(db, shift_id)
