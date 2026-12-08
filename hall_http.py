import http.client
import json
import sqlite3
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class Problem(Exception):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status = status
        self.code = code


class PeerUnavailable(Exception):
    pass


def json_text(value):
    return json.dumps(value, ensure_ascii=True, allow_nan=False, sort_keys=True, separators=(',', ':'))


def text(data, key):
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise Problem(400, 'invalid_field', f'{key} must be a nonempty string')
    return value


def array(data, key):
    value = data.get(key)
    if not isinstance(value, list):
        raise Problem(400, 'invalid_field', f'{key} must be an array')
    return value


def natural(data, key):
    value = data.get(key)
    if type(value) is not int or not 0 <= value <= 2**63 - 1:
        raise Problem(400, 'invalid_field', f'{key} must be a nonnegative SQLite integer')
    return value


@contextmanager
def session(path, *, write=False):
    db = sqlite3.connect(path, timeout=5, isolation_level=None)
    db.row_factory = sqlite3.Row
    try:
        db.execute('PRAGMA foreign_keys = ON')
        db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def initialize_db(path, *schemas):
    with session(path, write=True) as db:
        for schema in schemas:
            db.execute(schema)


def post_json(base, route, data, *, timeout=8):
    request = Request(base.rstrip('/') + route, json_text(data).encode(),
                      {'Content-Type': 'application/json'}, method='POST')
    try:
        try:
            response = urlopen(request, timeout=timeout)
        except HTTPError as error:
            response = error
        with response:
            payload = json.load(response)
            if not isinstance(payload, dict):
                raise ValueError('peer response must be an object')
            return response.status, payload
    except (URLError, OSError, http.client.HTTPException, ValueError) as error:
        raise PeerUnavailable(route) from error


class JsonHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def send_json(self, status, data):
        body = json_text(data).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        try:
            try:
                size = int(self.headers.get('Content-Length', ''))
                if size < 0:
                    raise ValueError('negative content length')
                data = json.loads(self.rfile.read(size).decode('utf-8'))
            except (ValueError, UnicodeError) as error:
                raise Problem(400, 'invalid_json', 'Expected a UTF-8 JSON object') from error
            if not isinstance(data, dict):
                raise Problem(400, 'invalid_json', 'Expected a JSON object')
            status, result = self.dispatch(self.path, data)
        except Problem as error:
            status, result = error.status, {'error': error.code, 'message': str(error)}
        except PeerUnavailable:
            status, result = 503, {'error': 'peer_unavailable'}
        except sqlite3.OperationalError as error:
            if getattr(error, 'sqlite_errorname', '') not in ('SQLITE_BUSY', 'SQLITE_LOCKED'):
                raise
            status, result = 503, {'error': 'database_busy'}
        try:
            self.send_json(status, result)
        except (BrokenPipeError, ConnectionResetError):
            pass


def make_server(handler, path, host, port, peer):
    server = ThreadingHTTPServer((host, port), handler)
    server.db_path = path
    server.peer = peer
    return server
