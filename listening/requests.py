from dataclasses import dataclass

from hall_http import Problem, text


SCHEMA = '''CREATE TABLE IF NOT EXISTS listening_requests (
    request_id TEXT PRIMARY KEY,
    edition_id TEXT NOT NULL,
    clip_id TEXT NOT NULL
)'''


class RequestParameterConflict(Problem):
    def __init__(self):
        super().__init__(409, 'request_conflict', 'Listening number has different parameters')


@dataclass(frozen=True)
class ListeningRequest:
    request_id: str
    edition_id: str
    clip_id: str

    @classmethod
    def from_json(cls, data):
        fields = ('request_id', 'edition_id', 'clip_id')
        if set(data) != set(fields):
            raise Problem(400, 'invalid_parameters', 'Expected exactly request_id, edition_id and clip_id')
        return cls(*(text(data, key) for key in fields))


def get_request(db, request_id):
    row = db.execute('SELECT * FROM listening_requests WHERE request_id = ?', (request_id,)).fetchone()
    return ListeningRequest(**dict(row)) if row else None


def bind_request(db, request):
    bound = get_request(db, request.request_id)
    if bound is None:
        db.execute('INSERT INTO listening_requests VALUES (?, ?, ?)',
                   (request.request_id, request.edition_id, request.clip_id))
    elif bound != request:
        raise RequestParameterConflict()
    return request
