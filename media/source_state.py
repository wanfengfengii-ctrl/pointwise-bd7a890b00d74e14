from hall_http import Problem


SCHEMA = '''CREATE TABLE IF NOT EXISTS sources (
    recording_id TEXT PRIMARY KEY,
    online INTEGER NOT NULL CHECK (online IN (0, 1))
)'''


class SourceUnavailable(Problem):
    def __init__(self, recording_id):
        super().__init__(409, 'source_offline', f'Source {recording_id} is offline')


def ensure_source_registered(db, recording_id):
    db.execute('INSERT OR IGNORE INTO sources VALUES (?, 1)', (recording_id,))


def get_source_state(db, recording_id):
    row = db.execute('SELECT online FROM sources WHERE recording_id = ?', (recording_id,)).fetchone()
    if row is None:
        raise Problem(404, 'source_missing', f'Source {recording_id} does not exist')
    return 'online' if row['online'] else 'offline'


def require_source_online(db, recording_id):
    if get_source_state(db, recording_id) == 'offline':
        raise SourceUnavailable(recording_id)


def deactivate_source(db, recording_id):
    get_source_state(db, recording_id)
    db.execute('UPDATE sources SET online = 0 WHERE recording_id = ?', (recording_id,))
    return get_source_state(db, recording_id)
