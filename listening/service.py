import argparse
import binascii
from base64 import b64decode
from dataclasses import asdict

from hall_http import (JsonHandler, PeerUnavailable, Problem, initialize_db, make_server, natural,
                       post_json, session, text)
from listening import closure, receipt_content, receipts, requests
from listening.delivery import listen


def fetch_release_clip(peer, edition_id, clip_id):
    status, data = post_json(peer, '/internal/clip', {'edition_id': edition_id, 'clip_id': clip_id})
    if status == 202:
        raise Problem(202, 'withdrawal_pending', 'Release is verifying withdrawal')
    if status >= 500:
        raise PeerUnavailable('/internal/clip')
    if status != 200:
        raise Problem(status, data.get('error', 'clip_unavailable'), data.get('message', 'Clip is unavailable'))
    try:
        audio = b64decode(data['audio_base64'], validate=True)
        provenance = data['provenance']
        if not audio or provenance['clip_id'] != clip_id:
            raise ValueError('wrong clip identity or missing payload')
    except (ValueError, TypeError, KeyError, binascii.Error) as error:
        raise PeerUnavailable('/internal/clip') from error
    return audio, provenance


class ListeningRequestHandler(JsonHandler):
    def _fetch_original(self, provenance):
        return receipt_content.fetch_receipt_content(self.server.peer, provenance)

    def dispatch(self, path, data):
        db_path = self.server.db_path
        if path == '/v1/listen':
            identity = requests.ListeningRequest.from_json(data)
            def fetch_clip(edition, clip):
                return fetch_release_clip(self.server.peer, edition, clip)

            return 200, listen(db_path, identity, fetch_clip, self._fetch_original)
        if path == '/internal/closure':
            with session(db_path) as db:
                conclusion = closure.assess_withdrawal(db, text(data, 'edition_id'), text(data, 'withdrawal_id'))
                return 200, asdict(conclusion)
        if path == '/v1/receipt':
            with session(db_path) as db:
                record = receipts.get_first_delivery(db, text(data, 'request_id'))
            return 200, receipts.redeem_receipt(record, self._fetch_original)
        with session(db_path) as db:
            if path == '/internal/watermark':
                return 200, {'watermark': receipts.get_delivery_watermark(db)}
            if path == '/internal/deliveries':
                after = natural(data, 'after')
                watermark = receipts.get_delivery_watermark(db)
                return 200, {'watermark': watermark, 'deliveries': receipts.list_deliveries(db, after, watermark)}
        raise Problem(404, 'route_missing', 'Unknown listening operation')


def run_listening_service(path, host, port, peer):
    initialize_db(path, requests.SCHEMA, receipts.SCHEMA, receipts.EDITION_INDEX)
    return make_server(ListeningRequestHandler, path, host, port, peer)


def main():
    parser = argparse.ArgumentParser(description='Community oral history listening desk')
    parser.add_argument('--db', required=True)
    parser.add_argument('--hall', required=True)
    parser.add_argument('--port', type=int, default=8766)
    args = parser.parse_args()
    with run_listening_service(args.db, '127.0.0.1', args.port, args.hall) as server:
        server.serve_forever()


if __name__ == '__main__':
    main()
