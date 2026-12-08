from dataclasses import dataclass

from hall_http import Problem
from media.recordings import get_recording_metadata


SCHEMA = '''CREATE TABLE IF NOT EXISTS clips (
    recording_id TEXT NOT NULL,
    version TEXT NOT NULL,
    clip_id TEXT NOT NULL,
    start INTEGER NOT NULL,
    stop INTEGER NOT NULL,
    PRIMARY KEY (recording_id, version, clip_id),
    FOREIGN KEY (recording_id, version) REFERENCES recordings(recording_id, version)
)'''


@dataclass(frozen=True)
class ClipReference:
    recording_id: str
    version: str
    clip_id: str
    start: int
    stop: int


def validate_interval(start, stop, sample_count):
    if type(start) is not int or type(stop) is not int or not 0 <= start < stop <= sample_count:
        raise Problem(400, 'invalid_interval', 'Expected integer endpoints with 0 <= start < stop <= sample count')


def get_clip_reference(db, recording_id, version, clip_id):
    row = db.execute('SELECT * FROM clips WHERE recording_id = ? AND version = ? AND clip_id = ?',
                     (recording_id, version, clip_id)).fetchone()
    if row is None:
        raise Problem(404, 'clip_missing', f'Clip {clip_id} does not exist at {recording_id}/{version}')
    return ClipReference(**dict(row))


def register_clip(db, recording_id, version, clip_id, start, stop):
    recording = get_recording_metadata(db, recording_id, version)
    validate_interval(start, stop, recording.sample_count)
    reference = ClipReference(recording_id, version, clip_id, start, stop)
    db.execute('INSERT OR IGNORE INTO clips VALUES (?, ?, ?, ?, ?)',
               (recording_id, version, clip_id, start, stop))
    if get_clip_reference(db, recording_id, version, clip_id) != reference:
        raise Problem(409, 'clip_conflict', 'Clip identity has different endpoints')
    return reference
