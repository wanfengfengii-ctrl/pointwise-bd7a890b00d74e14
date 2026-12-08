"""Rehearse the withdrawal with real HTTP replies held at the relay."""
import argparse
import json
import traceback
from concurrent.futures import ThreadPoolExecutor
from threading import Event

from hall_http import JsonHandler, PeerUnavailable, make_server, post_json
from tests.support import A, B, C, ApiCase, audio


class Relay(JsonHandler):
    def dispatch(self, route, data):
        status, result = post_json(self.server.peer, route, data)
        if route == '/v1/listen' and data.get('request_id') == 'alpha' and status == 200:
            self.server.delivered = result
            self.close_connection = True
            return None, None
        if route == '/internal/clip' and data == {'edition_id': 'E1', 'clip_id': 'B'} and status == 200:
            self.server.held.set()
            if not self.server.resume.wait(20):
                raise RuntimeError('Timed out waiting to release the recorded B reply')
        return status, result

    def send_json(self, status, data):
        if status is not None:
            super().send_json(status, data)


class Incident(ApiCase):
    def add_relay(self, peer):
        server = make_server(Relay, None, '127.0.0.1', 0, peer)
        server.delivered = None
        server.held, server.resume = Event(), Event()
        self.addCleanup(server.resume.set)
        return self._run(server)

    def exercise(self, b_first):
        self.initialize()
        self.publish()
        self.publish('E2', 'P2')
        self.open_shift()
        client = self.add_relay(self.listening.base)
        alpha = {'request_id': 'alpha', 'edition_id': 'E1', 'clip_id': 'A'}
        beta = {'request_id': 'beta', 'edition_id': 'E1', 'clip_id': 'B'}
        withdrawal = {'edition_id': 'E1', 'withdrawal_id': 'W1'}
        with self.assertRaises(PeerUnavailable):
            post_json(client.base, '/v1/listen', alpha)
        first = client.server.delivered
        self.assertIsNotNone(first, 'The relay never saw the first successful A response')
        self.assertEqual((audio(first), first['provenance']), (b'[22,33]', A))
        self.assertEqual(self.listening_call('/v1/receipt', request_id='alpha'), first)
        self.assertEqual([fact['request_id'] for fact in self.listening_call('/internal/deliveries', after=0)['deliveries']],
                         ['alpha'])

        issues = {}
        if b_first:
            beta_response = (200, self.listen('beta', 'B'))
            finished = self.withdraw()
            self.assertEqual(self.retire()['sources'][0]['state'], 'offline')
            withdrew_before_b = False
        else:
            relay = self.add_relay(self.hall.base)
            self.listening.server.peer = relay.base
            with ThreadPoolExecutor(max_workers=1) as worker:
                waiting = worker.submit(post_json, self.listening.base, '/v1/listen', beta, timeout=30)
                try:
                    self.assertTrue(relay.server.held.wait(5), 'No successful B source reply reached the relay')
                    self.listening_call('/v1/receipt', 404, request_id='beta')
                    status, finished = post_json(self.hall.base, '/v1/withdraw', withdrawal, timeout=14)
                    self.assertIn(status, (200, 202), finished)
                    withdrew_before_b = status == 200
                    if withdrew_before_b:
                        self.assertEqual(finished['state'], 'withdrawn')
                        self.assertEqual(self.retire()['sources'][0]['state'], 'offline')
                        self.hall_call('/v1/recording/samples', 409, recording_id='R1', version='v1')
                    else:
                        self.assertEqual((finished['state'], finished['conclusion']), ('pending', None))
                        self.retire(expected=409)
                        self.assertEqual(self.hall_call('/v1/source/state', recording_id='R1')['state'], 'online')
                finally:
                    relay.server.resume.set()
                beta_response = waiting.result(timeout=12)
            if not withdrew_before_b:
                finished = self.withdraw()
                self.assertEqual(self.retire()['sources'][0]['state'], 'offline')

        self.assertEqual(finished['state'], 'withdrawn')
        self.hall_call('/v1/recording/samples', 409, recording_id='R1', version='v1')
        self.restart_listening()
        after_a = post_json(self.listening.base, '/v1/receipt', {'request_id': 'alpha'})
        retry_a = post_json(self.listening.base, '/v1/listen', alpha)
        self.listen('alpha', 'B', expected=409)
        self.listen('new', expected=409)
        if after_a != (200, first) or retry_a != (200, first):
            issues['alpha_original_unredeemable'] = {'query': after_a, 'retry': retry_a, 'original': first}

        status_b, response_b = beta_response
        if status_b == 200:
            self.assertEqual((audio(response_b), response_b['provenance']), (b'[11,22]', B))
            if withdrew_before_b:
                issues['beta_delivered_after_retirement'] = response_b
            else:
                after_b = post_json(self.listening.base, '/v1/receipt', {'request_id': 'beta'})
                if after_b != beta_response:
                    issues['beta_original_unredeemable'] = {'query': after_b, 'original': response_b}
        else:
            self.assertFalse(b_first)
            self.assertIn(status_b, (202, 409), response_b)
            self.listening_call('/v1/receipt', 404, request_id='beta')
            self.listen('beta', 'B', expected=409)

        other = self.listen('other', 'C', 'E2')
        self.assertEqual((audio(other), other['provenance']), (b'[44,55]', C))
        sealed = self.seal()
        ids = [row['request_id'] for row in sealed['deliveries']]
        self.assertEqual(ids, ['alpha', 'beta', 'other'] if status_b == 200 else ['alpha', 'other'])
        self.assertEqual([row['edition_id'] for row in sealed['available_editions']], ['E2'])
        print(json.dumps({'withdrawal': finished, 'alpha_query': after_a, 'beta': beta_response,
                          'deliveries': ids, 'available': ['E2'], 'other': other}, ensure_ascii=False))
        return issues


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--b-first', action='store_true', help='Finish B before starting withdrawal')
    args = parser.parse_args()
    incident = Incident()
    try:
        incident.setUp()
        issues = incident.exercise(args.b_first)
    except Exception:
        traceback.print_exc()
        return 2
    finally:
        incident.doCleanups()
    if issues:
        print('WITHDRAWAL_RECEIPT_BOUNDARY ' + json.dumps(issues, ensure_ascii=False), flush=True)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
