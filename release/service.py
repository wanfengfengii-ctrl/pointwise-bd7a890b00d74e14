import argparse
import json
from dataclasses import asdict
from pathlib import Path

from desk import history, shifts
from desk.handover import get_handover, seal_handover
from hall_http import (JsonHandler, PeerUnavailable, Problem, array, initialize_db, make_server,
                       post_json, session, text)
from media import clips, recordings, source_state
from media.preview import read_clip_preview
from proof import drafts, results, review
from release import editions, queries
from release.publish import publish_edition
from release.withdraw import get_withdrawal, retire_unused_sources, withdraw_edition


SAMPLE_PATH = Path(__file__).resolve().parents[1] / 'samples' / 'workday.json'


def _recording_key(item):
    return text(item, 'recording_id'), text(item, 'version')


def _clip_key(item):
    return (*_recording_key(item), text(item, 'clip_id'))


def _proof_key(item):
    return text(item, 'proof_id'), text(item, 'revision')


def _maybe(operation, *args):
    try:
        return operation(*args)
    except Problem as error:
        if error.status != 404:
            raise
        return None


def initialize_workday(db):
    with SAMPLE_PATH.open(encoding='utf-8') as handle:
        manifest = json.load(handle)
    added = {'recordings': 0, 'clips': 0, 'proofs': 0}
    blocked = []
    matching_recordings = set()
    matching_clips = set()
    for item in manifest['recordings']:
        key = _recording_key(item)
        existing = _maybe(recordings.get_recording_metadata, db, *key)
        if existing is None:
            recordings.put_recording(db, *key, item['samples'])
            added['recordings'] += 1
        try:
            if recordings.read_recording_samples(db, *key) == item['samples']:
                matching_recordings.add(key)
        except source_state.SourceUnavailable:
            continue
    for item in manifest['clips']:
        key = _clip_key(item)
        existing = _maybe(clips.get_clip_reference, db, *key)
        if key[:2] not in matching_recordings:
            if existing is None:
                blocked.append({'kind': 'clip', 'key': key, 'reason': 'recording_dependency'})
            continue
        if existing is None:
            existing = clips.register_clip(db, *key, item['start'], item['stop'])
            added['clips'] += 1
        if (existing.start, existing.stop) == (item['start'], item['stop']):
            matching_clips.add(key)
    for item in manifest['proofs']:
        key = _proof_key(item)
        if drafts.current_revision(db, key[0]) is not None:
            continue
        if any(_clip_key(clip) not in matching_clips for clip in item['clips']):
            blocked.append({'kind': 'proof', 'key': key, 'reason': 'clip_dependency'})
            continue
        drafts.save_revision(db, *key, item['clips'])
        added['proofs'] += 1
    return {'added': added, 'blocked': blocked}


def query_listening_closure(peer, edition_id, withdrawal_id):
    status, result = post_json(peer, '/internal/closure', {'edition_id': edition_id, 'withdrawal_id': withdrawal_id})
    return result if status == 200 else None


def query_listening_deliveries(peer, after=None):
    route, data = ('/internal/watermark', {}) if after is None else ('/internal/deliveries', {'after': after})
    try:
        status, result = post_json(peer, route, data)
    except PeerUnavailable as error:
        raise Problem(202, 'delivery_range_pending', 'Listening could not verify the delivery range') from error
    watermark = result.get('watermark')
    if (status != 200 or type(watermark) is not int or not 0 <= watermark <= 2**63 - 1
            or (after is not None and (watermark < after or not isinstance(result.get('deliveries'), list)))):
        raise Problem(202, 'delivery_range_pending', 'Listening has no verified delivery range')
    return result


def _write_operation(path, db, data):
    match path:
        case '/v1/initialize':
            return initialize_workday(db)
        case '/v1/recording/put':
            return asdict(recordings.put_recording(db, *_recording_key(data), array(data, 'samples')))
        case '/v1/clip/register':
            return asdict(clips.register_clip(db, *_clip_key(data), data.get('start'), data.get('stop')))
        case '/v1/proof/save':
            draft = drafts.save_revision(db, *_proof_key(data), array(data, 'clips'))
        case '/v1/proof/revise':
            draft = drafts.revise_sequence(db, text(data, 'proof_id'), text(data, 'previous'),
                                           text(data, 'revision'), array(data, 'clips'))
        case '/v1/review/submit':
            return asdict(review.submit_review(db, *_proof_key(data), text(data, 'basis'), text(data, 'decision')))
        case '/v1/edition/publish':
            basis = text(data, 'basis') if 'basis' in data else None
            return asdict(publish_edition(db, text(data, 'edition_id'), *_proof_key(data), basis))
        case '/v1/source/retire':
            return {'sources': retire_unused_sources(db, text(data, 'edition_id'), text(data, 'withdrawal_id'))}
        case _:
            raise Problem(404, 'route_missing', 'Unknown hall write operation')
    return {'proof_id': draft.proof_id, 'revision': draft.revision, 'clips': draft.manifest()}


def _read_operation(path, db, data):
    match path:
        case '/v1/recording/versions':
            return {'versions': [asdict(item) for item in recordings.list_recording_versions(db, text(data, 'recording_id'))]}
        case '/v1/recording/samples':
            return {'samples': recordings.read_recording_samples(db, *_recording_key(data))}
        case '/v1/source/state':
            recording_id = text(data, 'recording_id')
            return {'recording_id': recording_id, 'state': source_state.get_source_state(db, recording_id)}
        case '/v1/clip/preview':
            return read_clip_preview(db, clips.get_clip_reference(db, *_clip_key(data))).for_http()
        case '/v1/proof/current':
            proof_id = text(data, 'proof_id')
            revision = drafts.current_revision(db, proof_id)
            if revision is None:
                raise Problem(404, 'revision_missing', 'Proof does not exist')
            return review.preview_revision(db, proof_id, revision)
        case '/v1/proof/preview':
            return review.preview_revision(db, *_proof_key(data))
        case '/v1/review/result':
            result = results.get_review_result(db, *_proof_key(data))
            if result is None:
                raise Problem(404, 'review_missing', 'Proof revision has no review')
            return asdict(result)
        case '/v1/edition/read':
            return asdict(editions.get_edition(db, text(data, 'edition_id')))
        case '/v1/edition/available':
            return {'editions': queries.list_available_editions(db)}
        case '/internal/clip':
            reference = queries.get_edition_clip(db, text(data, 'edition_id'), text(data, 'clip_id'))
            return read_clip_preview(db, reference).for_http()
        case '/v1/shift/read':
            return asdict(shifts.get_shift(db, text(data, 'shift_id')))
        case '/v1/handover/read':
            return asdict(get_handover(db, text(data, 'shift_id'), text(data, 'handover_id')))
        case _:
            raise Problem(404, 'route_missing', 'Unknown hall operation')


WRITE_ROUTES = {'/v1/initialize', '/v1/recording/put', '/v1/clip/register', '/v1/proof/save',
                '/v1/proof/revise', '/v1/review/submit', '/v1/edition/publish', '/v1/source/retire'}


class HallRequestHandler(JsonHandler):
    def _open_shift(self, shift_id):
        with session(self.server.db_path) as db:
            existing = _maybe(shifts.get_shift, db, shift_id)
        if existing is not None:
            return asdict(existing)
        facts = query_listening_deliveries(self.server.peer)
        with session(self.server.db_path, write=True) as db:
            return asdict(shifts.open_shift(db, shift_id, facts['watermark']))

    def _seal_handover(self, shift_id, handover_id):
        with session(self.server.db_path) as db:
            shift = shifts.get_shift(db, shift_id)
            if shift.handover_id is not None:
                return asdict(seal_handover(db, shift_id, handover_id, None, None))
        facts = query_listening_deliveries(self.server.peer, shift.after_sequence)
        with session(self.server.db_path, write=True) as db:
            return asdict(seal_handover(db, shift_id, handover_id, facts, queries.list_available_editions(db)))

    def dispatch(self, path, data):
        db_path = self.server.db_path
        if path in ('/v1/withdraw', '/v1/withdrawal'):
            edition_id, withdrawal_id = text(data, 'edition_id'), text(data, 'withdrawal_id')
            if path == '/v1/withdraw':
                record = withdraw_edition(db_path, edition_id, withdrawal_id,
                                          lambda edition, number: query_listening_closure(self.server.peer, edition, number))
            else:
                with session(db_path) as db:
                    record = get_withdrawal(db, edition_id, withdrawal_id)
            return (202 if record.state == 'pending' else 200), asdict(record)
        if path == '/v1/shift/open':
            return 200, self._open_shift(text(data, 'shift_id'))
        if path == '/v1/handover/seal':
            return 200, self._seal_handover(text(data, 'shift_id'), text(data, 'handover_id'))
        write = path in WRITE_ROUTES
        with session(db_path, write=write) as db:
            operation = _write_operation if write else _read_operation
            return 200, operation(path, db, data)


def run_hall_service(path, host, port, peer):
    initialize_db(path, source_state.SCHEMA, recordings.SCHEMA, clips.SCHEMA, drafts.SCHEMA,
                  drafts.HEAD_SCHEMA, results.SCHEMA, editions.SCHEMA, shifts.SCHEMA, history.SCHEMA)
    return make_server(HallRequestHandler, path, host, port, peer)


def main():
    parser = argparse.ArgumentParser(description='Community oral history hall')
    parser.add_argument('--db', required=True)
    parser.add_argument('--listening', required=True)
    parser.add_argument('--port', type=int, default=8765)
    args = parser.parse_args()
    with run_hall_service(args.db, '127.0.0.1', args.port, args.listening) as server:
        server.serve_forever()


if __name__ == '__main__':
    main()
