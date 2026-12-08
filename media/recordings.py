import json
from dataclasses import dataclass

from hall_http import Problem
from media.sample_bytes import encode_sample_bytes
from media.source_state import ensure_source_registered, require_source_online


SCHEMA = '''CREATE TABLE IF NOT EXISTS recordings (
    recording_id TEXT NOT NULL REFERENCES sources(recording_id),
    version TEXT NOT NULL,
    sample_count INTEGER NOT NULL,
    samples BLOB NOT NULL,
    PRIMARY KEY (recording_id, version)
)'''


@dataclass(frozen=True)
class RecordingVersion:
    recording_id: str
    version: str
    sample_count: int


def _lookup(db, recording_id, version):
    return db.execute('SELECT * FROM recordings WHERE recording_id = ? AND version = ?',
                      (recording_id, version)).fetchone()


def put_recording(db, recording_id, version, samples):
    encoded = encode_sample_bytes(samples)
    row = _lookup(db, recording_id, version)
    if row is not None and row['samples'] != encoded:
        raise Problem(409, 'version_conflict', 'Recording version has different samples')
    if row is None:
        ensure_source_registered(db, recording_id)
        db.execute('INSERT INTO recordings VALUES (?, ?, ?, ?)',
                   (recording_id, version, len(samples), encoded))
    return RecordingVersion(recording_id, version, len(samples))


def get_recording_metadata(db, recording_id, version):
    row = _lookup(db, recording_id, version)
    if row is None:
        raise Problem(404, 'recording_missing', f'Recording {recording_id}/{version} does not exist')
    return RecordingVersion(recording_id, version, row['sample_count'])


def read_recording_samples(db, recording_id, version):
    row = _lookup(db, recording_id, version)
    if row is None:
        raise Problem(404, 'recording_missing', f'Recording {recording_id}/{version} does not exist')
    require_source_online(db, recording_id)
    return json.loads(row['samples'])


def list_recording_versions(db, recording_id):
    rows = db.execute('SELECT recording_id, version, sample_count FROM recordings '
                      'WHERE recording_id = ? ORDER BY version', (recording_id,))
    return [RecordingVersion(**dict(row)) for row in rows]
