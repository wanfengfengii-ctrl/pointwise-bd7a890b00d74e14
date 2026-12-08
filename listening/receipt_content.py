from base64 import b64decode
from binascii import Error as InvalidBase64

from hall_http import PeerUnavailable, Problem, post_json


def fetch_receipt_content(peer, provenance):
    reference = {key: provenance[key] for key in ('recording_id', 'version', 'clip_id')}
    status, result = post_json(peer, '/v1/clip/preview', reference)
    if status != 200:
        raise Problem(status, result.get('error', 'receipt_content_unavailable'),
                      result.get('message', 'Could not read the original clip'))
    try:
        audio = b64decode(result['audio_base64'], validate=True)
        if not audio or result['provenance'] != provenance:
            raise ValueError('Receipt source no longer matches the delivered clip')
    except (InvalidBase64, KeyError, TypeError, ValueError) as error:
        raise PeerUnavailable('/v1/clip/preview') from error
    return audio
