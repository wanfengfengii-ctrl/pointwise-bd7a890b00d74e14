import json
from base64 import b64decode
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
import unittest

from hall_http import JsonHandler, make_server, post_json
from listening.service import run_listening_service
from release.service import run_hall_service


def reference(clip_id, recording_id='R1', version='v1'):
    return {'recording_id': recording_id, 'version': version, 'clip_id': clip_id}


A = {**reference('A'), 'start': 1, 'stop': 3}
B = {**reference('B'), 'start': 0, 'stop': 2}
C = {**reference('C', 'R2'), 'start': 0, 'stop': 2}


def audio(result):
    return b64decode(result['audio_base64'], validate=True)


def scenario(case_id, inputs, expected, actual, downstream_expected, downstream_actual, code_paths, oracle):
    evidence = {'case_id': case_id, 'input': inputs, 'expected': expected, 'actual': actual,
                'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
                'code_paths': code_paths, 'oracle': oracle}
    print('POINTWISE_SCENARIO ' + json.dumps(evidence, ensure_ascii=True, sort_keys=True), flush=True)


class RunningHTTP:
    def __init__(self, server):
        self.server = server
        self.port = server.server_address[1]
        self.base = f'http://127.0.0.1:{self.port}'
        self.thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True)
        self.thread.start()

    def close(self):
        if self.thread.is_alive():
            self.server.shutdown()
            self.thread.join()
        self.server.server_close()


class HoldReplyHandler(JsonHandler):
    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        status, result = post_json(self.server.peer, self.path, data)
        if self.path == self.server.hold_route and not self.server.held.is_set():
            self.server.held.set()
            self.server.release.wait(5)
            self.close_connection = True
            return
        self.send_json(status, result)


class ApiCase(unittest.TestCase):
    def setUp(self):
        self.resources = ExitStack()
        self.addCleanup(self.resources.close)
        directory = Path(self.resources.enter_context(TemporaryDirectory()))
        self.hall_db = directory / 'hall.sqlite'
        self.listening_db = directory / 'listening.sqlite'
        self.hall = self._run(run_hall_service(self.hall_db, '127.0.0.1', 0, ''))
        self.listening = self._run(run_listening_service(self.listening_db, '127.0.0.1', 0, self.hall.base))
        self.hall.server.peer = self.listening.base

    def _run(self, server):
        running = RunningHTTP(server)
        self.resources.callback(running.close)
        return running

    def hold_listening_reply(self, route):
        server = make_server(HoldReplyHandler, None, '127.0.0.1', 0, self.listening.base)
        server.hold_route = route
        server.held, server.release = Event(), Event()
        relay = self._run(server)
        self.resources.callback(server.release.set)
        self.hall.server.peer = relay.base
        return server.held, server.release

    def restart_listening(self):
        port = self.listening.port
        self.listening.close()
        self.listening = self._run(run_listening_service(self.listening_db, '127.0.0.1', port, self.hall.base))

    def _request(self, target, path, expected, data):
        status, result = post_json(target.base, path, data)
        self.assertEqual(status, expected, (path, data, result))
        return result

    def hall_call(self, path, expected=200, **data):
        return self._request(self.hall, path, expected, data)

    def listening_call(self, path, expected=200, **data):
        return self._request(self.listening, path, expected, data)

    def initialize(self):
        return self.hall_call('/v1/initialize')

    def approve(self, proof_id='P1', revision='r1', decision='approved'):
        draft = self.hall_call('/v1/proof/preview', proof_id=proof_id, revision=revision)
        return self.hall_call('/v1/review/submit', proof_id=proof_id, revision=revision,
                              basis=draft['basis'], decision=decision)

    def publish(self, edition_id='E1', proof_id='P1', revision='r1'):
        self.approve(proof_id, revision)
        return self.hall_call('/v1/edition/publish', edition_id=edition_id, proof_id=proof_id, revision=revision)

    def listen(self, request_id, clip_id='A', edition_id='E1', expected=200):
        return self.listening_call('/v1/listen', expected, request_id=request_id, clip_id=clip_id, edition_id=edition_id)

    def withdraw(self, edition_id='E1', withdrawal_id='W1', expected=200):
        return self.hall_call('/v1/withdraw', expected, edition_id=edition_id, withdrawal_id=withdrawal_id)

    def retire(self, edition_id='E1', withdrawal_id='W1', expected=200):
        return self.hall_call('/v1/source/retire', expected, edition_id=edition_id, withdrawal_id=withdrawal_id)

    def open_shift(self, shift_id='S1'):
        return self.hall_call('/v1/shift/open', shift_id=shift_id)

    def seal(self, shift_id='S1', handover_id='H1', expected=200):
        return self.hall_call('/v1/handover/seal', expected, shift_id=shift_id, handover_id=handover_id)
