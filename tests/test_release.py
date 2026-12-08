from hall_http import session
from tests.support import A, B, ApiCase, audio, reference, scenario


class ReleaseTests(ApiCase):
    def test_v1_pinned_version(self):
        self.initialize()
        key = {'recording_id': 'R1', 'version': 'v2'}
        self.hall_call('/v1/recording/put', **key, samples=[101, 202, 303])
        self.hall_call('/v1/recording/put', **key, samples=[101, 202, 303])
        conflict = self.hall_call('/v1/recording/put', 409, **key, samples=[9, 8, 7])
        self.assertEqual(conflict['error'], 'version_conflict')
        versions = self.hall_call('/v1/recording/versions', recording_id='R1')['versions']
        self.assertEqual([(item['version'], item['sample_count']) for item in versions], [('v1', 3), ('v2', 3)])
        preview = self.hall_call('/v1/proof/preview', proof_id='P1', revision='r1')['clips'][0]
        edition = self.publish()
        delivered = self.listen('pinned')
        self.assertEqual((preview['samples'], audio(preview), preview['provenance']), ([22, 33], b'[22,33]', A))
        self.assertEqual(edition['clips'], [A, B])
        self.assertEqual((audio(delivered), delivered['provenance']), (b'[22,33]', A))
        self.assertEqual(self.hall_call('/v1/recording/samples', **key)['samples'], [101, 202, 303])
        scenario('V1.PinnedVersion', {'v1': [11, 22, 33], 'v2': [101, 202, 303], 'reference': A},
                 {'samples': [22, 33], 'provenance': A}, {'samples': preview['samples'], 'provenance': preview['provenance']},
                 {'audio': '[22,33]', 'provenance': A}, {'audio': audio(delivered).decode(), 'provenance': delivered['provenance']},
                 ['media/recordings.py', 'media/preview.py', 'release/publish.py', 'listening/delivery.py'],
                 'The original zero-based positions 1 and 2 still hold 22 and 33 after v2 is added.')

    def test_v1_overlapping_clips(self):
        self.initialize()
        entries = self.hall_call('/v1/proof/preview', proof_id='P1', revision='r1')['clips']
        self.assertEqual([(item['samples'], audio(item), item['provenance']) for item in entries],
                         [([22, 33], b'[22,33]', A), ([11, 22], b'[11,22]', B)])
        self.publish()
        result = self.listen('overlap', 'B')
        self.assertEqual((audio(result), result['provenance']), (b'[11,22]', B))
        scenario('V1.OverlappingClips', {'samples': [11, 22, 33], 'ranges': [[1, 3], [0, 2]]},
                 ['[22,33]', '[11,22]'], [audio(item).decode() for item in entries], '[11,22]', audio(result).decode(),
                 ['media/clips.py', 'media/preview.py', 'media/sample_bytes.py', 'proof/sequence.py', 'listening/delivery.py'],
                 'The intervals share position 1 and each keeps its distinct provenance.')

    def test_v2_invalid_intervals(self):
        self.initialize()
        invalid = [(1, 4), (1, 1), (-1, 2), (2, 1), (False, 2), (0, 2.0), (None, 2)]
        for start, stop in invalid:
            with self.subTest(start=start, stop=stop):
                ref = reference('invalid')
                result = self.hall_call('/v1/clip/register', 400, **ref, start=start, stop=stop)
                self.assertEqual(result['error'], 'invalid_interval')
                self.hall_call('/v1/clip/preview', 404, **ref)
                unavailable = self.hall_call('/v1/proof/save', 404, proof_id='invalid', revision='r1', clips=[ref])
                self.assertEqual(unavailable['error'], 'clip_missing')
                self.hall_call('/v1/proof/current', 404, proof_id='invalid')
        self.hall_call('/v1/recording/put', recording_id='empty', version='v1', samples=[])
        self.hall_call('/v1/clip/register', 400, **reference('none', 'empty'), start=0, stop=1)
        for i, samples in enumerate(([None], [True], [3.5])):
            self.hall_call('/v1/recording/put', 400, recording_id='invalid', version=str(i), samples=samples)
        self.assertEqual(self.hall_call('/v1/recording/versions', recording_id='invalid')['versions'], [])
        result = self.hall_call('/v1/clip/register', 400, **reference('outside'), start=1, stop=4)
        following = self.hall_call('/v1/proof/save', 404, proof_id='outside', revision='r1', clips=[reference('outside')])
        self.assertEqual((result['error'], following['error']), ('invalid_interval', 'clip_missing'))
        scenario('V2', {'sample_count': 3, 'range': [1, 4]}, 'invalid_interval', result['error'],
                 'clip_missing', following['error'], ['media/clips.py', 'proof/sequence.py', 'proof/drafts.py'],
                 'The exclusive endpoint 4 exceeds the source length 3.')

    def test_v3_reorder_cannot_reuse_approval(self):
        self.initialize()
        old = self.approve()
        changed = self.hall_call('/v1/proof/revise', proof_id='P1', previous='r1', revision='r2',
                                 clips=[reference('B'), reference('A')])
        self.assertEqual(changed['clips'], [B, A])
        latest = self.hall_call('/v1/proof/current', proof_id='P1')
        self.assertEqual(latest['review_state'], 'unreviewed')
        for revision in ('r1', 'r2'):
            self.hall_call('/v1/review/submit', 409, proof_id='P1', revision=revision,
                           basis=old['basis'], decision='approved')
        denied = self.hall_call('/v1/edition/publish', 409, edition_id='Enew', proof_id='P1', revision='r2', basis=old['basis'])
        self.assertEqual(denied['error'], 'approval_required')
        missing = self.hall_call('/v1/edition/read', 404, edition_id='Enew')
        self.assertEqual(missing['error'], 'edition_missing')
        self.assertEqual(self.hall_call('/v1/edition/available')['editions'], [])
        self.assertEqual(self.hall_call('/v1/review/result', proof_id='P1', revision='r1'), old)
        scenario('V3', {'signed': ['A', 'B'], 'proposed': ['B', 'A']}, 'unreviewed', latest['review_state'],
                 'edition_missing', missing['error'], ['proof/drafts.py', 'proof/review.py', 'release/publish.py'],
                 'A signature for ordered revision r1 does not cover the reordered r2.')
        self.approve('P1', 'r2')
        fresh = self.hall_call('/v1/edition/publish', edition_id='Enew', proof_id='P1', revision='r2')
        self.assertEqual(fresh['clips'], [B, A])

    def test_v3_rejected_review(self):
        self.initialize()
        rejected = self.approve(decision='rejected')
        self.assertEqual(rejected['decision'], 'rejected')
        self.hall_call('/v1/edition/publish', 409, edition_id='E1', proof_id='P1', revision='r1')
        self.hall_call('/v1/edition/read', 404, edition_id='E1')
        self.listen('unpublished', expected=404)

    def test_v4_fill_missing_preserves_edited_proof(self):
        first = self.initialize()
        self.assertEqual(first, {'added': {'recordings': 2, 'clips': 3, 'proofs': 2}, 'blocked': []})
        self.hall_call('/v1/proof/revise', proof_id='P1', previous='r1', revision='edited',
                       clips=[reference('B'), reference('A')])
        # Start the second initialization with an independently incomplete seed.
        with session(self.hall_db, write=True) as db:
            db.execute('DELETE FROM proof_heads WHERE proof_id = ?', ('P2',))
            db.execute('DELETE FROM proof_revisions WHERE proof_id = ?', ('P2',))
            db.execute('DELETE FROM clips WHERE recording_id = ?', ('R2',))
        filled = self.initialize()
        repeated = self.initialize()
        self.assertEqual(filled, {'added': {'recordings': 0, 'clips': 1, 'proofs': 1}, 'blocked': []})
        self.assertEqual(repeated, {'added': {'recordings': 0, 'clips': 0, 'proofs': 0}, 'blocked': []})
        data = self.hall_call('/v1/proof/current', proof_id='P1')
        edited_order = [item['provenance']['clip_id'] for item in data['clips']]
        self.assertEqual((data['revision'], edited_order), ('edited', ['B', 'A']))
        self.assertEqual(self.hall_call('/v1/proof/current', proof_id='P2')['revision'], 'r1')
        with session(self.hall_db) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM proof_revisions').fetchone()[0], 3)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM clips').fetchone()[0], 3)
            for table in ('proof_results', 'editions', 'handovers'):
                self.assertEqual(db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0], 0)
        scenario('V4', {'edited_order': ['B', 'A'], 'omitted': ['R2/v1/C', 'P2/r1']},
                 {'recordings': 0, 'clips': 1, 'proofs': 1}, filled['added'], ['B', 'A'], edited_order,
                 ['release/service.py', 'proof/drafts.py', 'media/clips.py'],
                 'The two missing identities are inserted once and the edited head still points to the new revision.')

    def test_v4_conflicting_dependencies_are_reported(self):
        self.hall_call('/v1/recording/put', recording_id='R1', version='v1', samples=[99, 98, 97])
        result = self.initialize()
        self.assertEqual(result['added'], {'recordings': 1, 'clips': 1, 'proofs': 1})
        self.assertEqual(result['blocked'], [
            {'kind': 'clip', 'key': ['R1', 'v1', 'A'], 'reason': 'recording_dependency'},
            {'kind': 'clip', 'key': ['R1', 'v1', 'B'], 'reason': 'recording_dependency'},
            {'kind': 'proof', 'key': ['P1', 'r1'], 'reason': 'clip_dependency'},
        ])
        self.assertEqual(self.hall_call('/v1/recording/samples', recording_id='R1', version='v1')['samples'], [99, 98, 97])
        self.hall_call('/v1/proof/current', 404, proof_id='P1')
