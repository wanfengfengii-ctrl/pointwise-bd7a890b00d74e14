from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from tests.support import A, ApiCase, audio, scenario


class ListeningTests(ApiCase):
    def test_v5_same_parameters_redeem_and_changed_parameters_conflict(self):
        self.initialize()
        self.publish()
        self.open_shift()
        first = self.listen('alpha')
        repeated = self.listen('alpha')
        self.assertEqual(repeated, first)
        self.assertEqual(self.listening_call('/v1/receipt', request_id='alpha'), first)
        self.assertEqual((audio(first), first['provenance'], first['receipt']), (b'[22,33]', A, {'id': 'L1', 'sequence': 1}))
        changed = self.listen('alpha', 'B', expected=409)
        self.assertEqual(changed['error'], 'request_conflict')
        self.listen('absent-clip', 'X', expected=404)
        absent = self.listening_call('/v1/receipt', 404, request_id='absent-clip')
        self.assertNotIn('receipt', absent)
        handover = self.seal()
        request_ids = [delivery['request_id'] for delivery in handover['deliveries']]
        self.assertEqual(request_ids, ['alpha'])
        self.assertEqual(handover['through_sequence'], 1)
        scenario('V5', {'requests': [['alpha', 'A'], ['alpha', 'A'], ['alpha', 'B']]},
                 {'repeat': '[22,33]', 'changed': 'request_conflict'},
                 {'repeat': audio(repeated).decode(), 'changed': changed['error']}, ['alpha'], request_ids,
                 ['listening/requests.py', 'listening/delivery.py', 'listening/receipts.py', 'desk/handover.py'],
                 'One original number delivers once and keeps the exact first receipt.')

    def test_concurrent_retries_produce_one_formal_delivery(self):
        self.initialize()
        self.publish()
        barrier = Barrier(2, timeout=5)

        def request():
            barrier.wait()
            return self.listen('same-number')

        with ThreadPoolExecutor(max_workers=2) as pool:
            first, second = [pool.submit(request) for _ in range(2)]
            self.assertEqual(first.result(timeout=8), second.result(timeout=8))
        facts = self.listening_call('/internal/deliveries', after=0)
        self.assertEqual(facts['watermark'], 1)
        self.assertEqual([fact['request_id'] for fact in facts['deliveries']], ['same-number'])
