from concurrent.futures import ThreadPoolExecutor

from hall_http import post_json
from tests.support import A, C, ApiCase, audio, reference, scenario


class WithdrawalTests(ApiCase):
    def test_v7_receipt_after_restart(self):
        self.initialize()
        self.publish()
        original = self.listen('alpha')
        withdrawn = self.withdraw()
        self.assertEqual(withdrawn['state'], 'withdrawn')
        self.assertEqual(withdrawn['conclusion'], {'edition_id': 'E1', 'withdrawal_id': 'W1', 'closed': True,
                                                   'preserved': True, 'delivery_count': 1})
        self.assertEqual(self.withdraw(), withdrawn)
        self.assertEqual(self.hall_call('/v1/withdrawal', edition_id='E1', withdrawal_id='W1'), withdrawn)
        self.withdraw(withdrawal_id='wrong', expected=409)
        result = self.retire()
        self.assertEqual(result['sources'], [{'recording_id': 'R1', 'state': 'offline', 'active_editions': []}])
        self.assertEqual(self.retire(), result)
        self.hall_call('/v1/recording/samples', 409, recording_id='R1', version='v1')
        self.hall_call('/v1/clip/preview', 409, **reference('A'))
        versions = self.hall_call('/v1/recording/versions', recording_id='R1')['versions']
        self.assertEqual(versions, [{'recording_id': 'R1', 'version': 'v1', 'sample_count': 3}])
        self.restart_listening()
        receipt = self.listening_call('/v1/receipt', request_id='alpha')
        self.assertEqual(receipt, original)
        self.assertEqual((audio(receipt), receipt['provenance']), (b'[22,33]', A))
        self.assertEqual(self.listen('alpha'), original)
        self.listen('alpha', 'B', expected=409)
        refused = self.listen('new', expected=409)
        self.assertEqual(refused['error'], 'edition_withdrawn')
        self.listening_call('/v1/receipt', 404, request_id='new')
        facts = self.listening_call('/internal/deliveries', after=0)
        self.assertEqual([fact['request_id'] for fact in facts['deliveries']], ['alpha'])
        scenario('V7.ReceiptAfterRestart', {'request_id': 'alpha', 'recording': 'R1', 'range': [1, 3]},
                 {'audio': '[22,33]', 'provenance': A}, {'audio': audio(receipt).decode(), 'provenance': receipt['provenance']},
                 {'source': 'offline', 'new': 'edition_withdrawn'},
                 {'source': result['sources'][0]['state'], 'new': refused['error']},
                 ['release/withdraw.py', 'media/source_state.py', 'listening/receipt_content.py', 'listening/delivery.py'],
                 'Stop the source, reopen the listening service on its independent SQLite file and compare the complete original receipt.')

    def test_v7_shared_source_across_versions(self):
        self.initialize()
        self.publish()
        edition = self.hall_call('/v1/edition/publish', edition_id='Esame', proof_id='P1', revision='r1')
        self.assertEqual(edition['state'], 'published')
        self.hall_call('/v1/recording/put', recording_id='R1', version='v2', samples=[101, 202, 303])
        other = reference('D', 'R1', 'v2')
        self.hall_call('/v1/clip/register', **other, start=0, stop=2)
        self.hall_call('/v1/proof/save', proof_id='P3', revision='r1', clips=[other])
        self.publish('E3', 'P3')
        self.withdraw()
        state = self.retire()['sources'][0]
        self.assertEqual(state, {'recording_id': 'R1', 'state': 'online', 'active_editions': ['E3', 'Esame']})
        self.assertEqual(audio(self.listen('same', 'B', 'Esame')), b'[11,22]')
        third = self.listen('version2', 'D', 'E3')
        self.assertEqual(audio(third), b'[101,202]')
        self.assertEqual(third['provenance'], {**other, 'start': 0, 'stop': 2})
        self.withdraw('Esame', 'Wsame')
        self.assertEqual(self.retire('Esame', 'Wsame')['sources'][0]['active_editions'], ['E3'])
        self.withdraw('E3', 'W3')
        self.assertEqual(self.retire('E3', 'W3')['sources'][0]['state'], 'offline')
        self.hall_call('/v1/edition/publish', 409, edition_id='E4', proof_id='P3', revision='r1')
        scenario('V7.SharedSource', {'retired_edition': 'E1', 'other_versions': ['v1', 'v2']},
                 'online', state['state'], '[101,202]', audio(third).decode(),
                 ['release/queries.py', 'release/withdraw.py', 'media/source_state.py', 'listening/delivery.py'],
                 'Source use is shared by the recording identifier across both recorded versions.')

    def test_v7_handover_after_withdrawal(self):
        self.initialize()
        self.publish()
        self.publish('E2', 'P2')
        self.open_shift()
        historical = self.listen('old')
        self.withdraw()
        self.retire()
        sealed = self.seal()
        self.assertEqual([row['provenance'] for row in sealed['deliveries']], [A])
        self.assertEqual(sealed['deliveries'][0]['receipt'], historical['receipt'])
        self.assertEqual([item['edition_id'] for item in sealed['available_editions']], ['E2'])
        self.assertEqual(self.hall_call('/v1/handover/read', shift_id='S1', handover_id='H1'), sealed)

    def test_v8_held_conclusion_and_isolated_edition(self):
        self.initialize()
        self.publish()
        self.publish('E2', 'P2')
        self.listen('alpha')
        held, release = self.hold_listening_reply('/internal/closure')
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending_call = pool.submit(post_json, self.hall.base, '/v1/withdraw',
                                       {'edition_id': 'E1', 'withdrawal_id': 'W1'})
            try:
                self.assertTrue(held.wait(4), 'no live closure response arrived at the relay')
                pending = self.hall_call('/v1/withdrawal', 202, edition_id='E1', withdrawal_id='W1')
                self.assertEqual(pending['state'], 'pending')
                self.assertIsNone(pending['conclusion'])
                self.retire(expected=409)
                source = self.hall_call('/v1/source/state', recording_id='R1')
                self.assertEqual(source['state'], 'online')
                self.assertEqual([edition['edition_id'] for edition in self.hall_call('/v1/edition/available')['editions']], ['E2'])
                self.listen('target-in-review', expected=202)
                self.listening_call('/v1/receipt', 404, request_id='target-in-review')
                other = self.listen('other', 'C', 'E2')
                self.assertEqual((audio(other), other['provenance']), (b'[44,55]', C))
                self.assertFalse(pending_call.done(), 'release received the conclusion while the relay was holding it')
            finally:
                release.set()
            status, after_drop = pending_call.result(timeout=8)
        self.assertEqual((status, after_drop['state']), (202, 'pending'))
        completed = self.withdraw()
        self.assertEqual((completed['state'], completed['conclusion']['delivery_count']), ('withdrawn', 1))
        self.assertEqual(self.retire()['sources'][0]['state'], 'offline')
        scenario('V8', {'held': 'E1/W1', 'other_edition': 'E2'}, {'state': 'pending', 'source': 'online'},
                 {'state': pending['state'], 'source': source['state']}, '[44,55]', audio(other).decode(),
                 ['release/withdraw.py', 'release/service.py', 'listening/closure.py', 'listening/service.py'],
                 'A live relay withholds the real response while the other edition completes and the source remains online.')
