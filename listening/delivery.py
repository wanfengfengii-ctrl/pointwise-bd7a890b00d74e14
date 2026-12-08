from hall_http import PeerUnavailable, Problem, session
from listening.receipts import get_first_delivery, redeem_receipt, render_receipt, save_first_delivery
from listening.requests import bind_request


def listen(path, request, fetch_clip, fetch_original):
    with session(path, write=True) as db:
        bind_request(db, request)
        record = get_first_delivery(db, request.request_id)
    if record is not None:
        return redeem_receipt(record, fetch_original)

    material = None
    failure = None
    try:
        material = fetch_clip(request.edition_id, request.clip_id)
    except PeerUnavailable:
        failure = Problem(202, 'edition_pending', 'The published clip could not be verified')
    except Problem as error:
        failure = error

    response = None
    with session(path, write=True) as db:
        record = get_first_delivery(db, request.request_id)
        if record is None:
            if failure is not None:
                raise failure
            audio, provenance = material
            record = save_first_delivery(db, request, provenance)
            response = render_receipt(record, audio)
    return response if response is not None else redeem_receipt(record, fetch_original)
