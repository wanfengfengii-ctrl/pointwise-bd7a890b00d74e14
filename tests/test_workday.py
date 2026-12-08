import unittest

from tests.support import A, B, C, ApiCase, audio, scenario


class WorkdayTests(ApiCase):
    def test_workday(self):
        initialized = self.initialize()
        self.assertEqual(initialized, {'added': {'recordings': 2, 'clips': 3, 'proofs': 2}, 'blocked': []})
        previews = self.hall_call('/v1/proof/preview', proof_id='P1', revision='r1')['clips']
        self.assertEqual([(item['samples'], audio(item), item['provenance']) for item in previews],
                         [([22, 33], b'[22,33]', A), ([11, 22], b'[11,22]', B)])
        self.publish()
        self.publish('E2', 'P2')
        self.open_shift()
        first = self.listen('guide-a')
        self.assertEqual(self.listen('guide-a'), first)
        self.assertEqual((audio(first), first['provenance']), (b'[22,33]', A))
        self.assertEqual(self.withdraw()['state'], 'withdrawn')
        self.assertEqual(self.retire()['sources'][0]['state'], 'offline')
        self.restart_listening()
        redeemed = self.listening_call('/v1/receipt', request_id='guide-a')
        self.assertEqual(redeemed, first)
        self.listen('blocked', 'B', expected=409)
        remaining = self.listen('guide-c', 'C', 'E2')
        self.assertEqual((audio(remaining), remaining['provenance']), (b'[44,55]', C))
        handover = self.seal()
        historic = [item['provenance']['clip_id'] for item in handover['deliveries']]
        current = [item['edition_id'] for item in handover['available_editions']]
        self.assertEqual((historic, current), (['A', 'C'], ['E2']))
        self.assertEqual(self.hall_call('/v1/handover/read', shift_id='S1', handover_id='H1'), handover)
        scenario('V1', {'recording': [11, 22, 33], 'interval': [1, 3]}, [22, 33], previews[0]['samples'],
                 '[22,33]', audio(first).decode(),
                 ['media/preview.py', 'proof/sequence.py', 'release/publish.py', 'listening/delivery.py'],
                 'Positions 1 and 2 contain exactly 22 and 33, and those values reach the issued payload.')
        scenario('V7', {'withdrawn': 'E1', 'live': 'E2'}, {'historical': ['A', 'C'], 'live': ['E2']},
                 {'historical': historic, 'live': current}, '[22,33]', audio(redeemed).decode(),
                 ['release/withdraw.py', 'desk/handover.py', 'listening/receipts.py'],
                 'The previously delivered clip stays redeemable after retirement and the current list reflects only the remaining edition.')
        print('工作日结班 ' + str({'试听原执': redeemed, '交接号': handover['handover_id'],
                                      '实际交付': historic, '可领卷': current}), flush=True)


if __name__ == '__main__':
    unittest.main()
