import json
from base64 import b64encode
from dataclasses import dataclass

from hall_http import Problem, json_text


SCHEMA = '''CREATE TABLE IF NOT EXISTS deliveries (
    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id TEXT NOT NULL UNIQUE REFERENCES listening_requests(request_id),
    edition_id TEXT NOT NULL,
    clip_id TEXT NOT NULL,
    provenance TEXT NOT NULL
)'''
EDITION_INDEX = 'CREATE INDEX IF NOT EXISTS deliveries_edition ON deliveries(edition_id)'


@dataclass(frozen=True)
class ReceiptRecord:
    sequence: int
    request_id: str
    edition_id: str
    clip_id: str
    provenance: dict

    def summary(self):
        return {'request_id': self.request_id, 'edition_id': self.edition_id, 'clip_id': self.clip_id,
                'provenance': self.provenance,
                'receipt': {'id': f'L{self.sequence}', 'sequence': self.sequence}}


def _receipt(row):
    values = dict(row)
    values['provenance'] = json.loads(values['provenance'])
    return ReceiptRecord(**values)


def save_first_delivery(db, request, provenance):
    cursor = db.execute('INSERT INTO deliveries (request_id, edition_id, clip_id, provenance) VALUES (?, ?, ?, ?)',
                        (request.request_id, request.edition_id, request.clip_id, json_text(provenance)))
    sequence = cursor.lastrowid
    return ReceiptRecord(sequence, request.request_id, request.edition_id, request.clip_id, provenance)


def get_first_delivery(db, request_id):
    row = db.execute('SELECT * FROM deliveries WHERE request_id = ?', (request_id,)).fetchone()
    return _receipt(row) if row else None


def render_receipt(record, audio):
    return {**record.summary(), 'audio_base64': b64encode(audio).decode('ascii')}


def redeem_receipt(record, fetch_original):
    if record is None:
        raise Problem(404, 'receipt_missing', 'No formal delivery for this number')
    return render_receipt(record, fetch_original(record.provenance))


def list_deliveries(db, after, through):
    rows = db.execute('SELECT * FROM deliveries WHERE sequence > ? AND sequence <= ? ORDER BY sequence',
                      (after, through))
    return [_receipt(row).summary() for row in rows]


def get_delivery_watermark(db):
    return db.execute('SELECT COALESCE(MAX(sequence), 0) FROM deliveries').fetchone()[0]
