from tests.support import A, B, ApiCase, scenario


class HandoverTests(ApiCase):
    def test_v6_sealed_snapshot_does_not_follow_new_shift(self):
        self.initialize()
        self.publish()
        self.open_shift()
        self.listen('Z', 'B')
        self.listen('A')
        old = self.seal()
        self.assertEqual((old['after_sequence'], old['through_sequence']), (0, 2))
        self.assertEqual([row['request_id'] for row in old['deliveries']], ['Z', 'A'])
        self.assertEqual([row['provenance'] for row in old['deliveries']], [B, A])
        self.assertEqual([item['edition_id'] for item in old['available_editions']], ['E1'])
        new_shift = self.open_shift('S2')
        self.assertEqual(new_shift['after_sequence'], 2)
        self.publish('E2', 'P2')
        self.listen('new', 'C', 'E2')
        current = self.seal('S2', 'H2')
        self.assertEqual([row['request_id'] for row in current['deliveries']], ['new'])
        self.assertEqual([item['edition_id'] for item in current['available_editions']], ['E1', 'E2'])
        reopened = self.hall_call('/v1/handover/read', shift_id='S1', handover_id='H1')
        self.assertEqual(reopened, old)
        self.assertEqual(self.seal(), old)
        self.seal('S1', 'wrong', expected=409)
        self.hall_call('/v1/handover/read', 404, shift_id='S1', handover_id='H2')
        self.seal('missing', 'H3', expected=404)
        scenario('V6', {'older_receipts': ['Z', 'A'], 'later_receipt': 'new'}, ['Z', 'A'],
                 [row['request_id'] for row in old['deliveries']], ['Z', 'A'],
                 [row['request_id'] for row in reopened['deliveries']],
                 ['listening/receipts.py', 'desk/reconcile.py', 'desk/handover.py', 'desk/history.py'],
                 'Z precedes A by formal delivery sequence, irrespective of lexical request order.')

    def test_unavailable_capture_never_seals_an_empty_shift(self):
        self.open_shift()
        self.listening.close()
        pending = self.seal(expected=202)
        self.assertEqual(pending['error'], 'delivery_range_pending')
        shift = self.hall_call('/v1/shift/read', shift_id='S1')
        self.assertIsNone(shift['through_sequence'])
        self.assertIsNone(shift['handover_id'])
        self.hall_call('/v1/handover/read', 404, shift_id='S1', handover_id='H1')
        self.restart_listening()
        sealed = self.seal()
        self.assertEqual((sealed['after_sequence'], sealed['through_sequence'], sealed['deliveries']), (0, 0, []))
