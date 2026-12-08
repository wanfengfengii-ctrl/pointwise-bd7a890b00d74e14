from dataclasses import asdict

from desk.history import SealedHandover, read_handover, store_handover
from desk.reconcile import reconcile_deliveries
from desk.shifts import get_shift, seal_shift
from hall_http import Problem


def get_handover(db, shift_id, handover_id):
    get_shift(db, shift_id)
    return read_handover(db, shift_id, handover_id)


def seal_handover(db, shift_id, handover_id, facts, available_editions):
    shift = get_shift(db, shift_id)
    if shift.handover_id is not None:
        if shift.handover_id != handover_id:
            raise Problem(409, 'shift_sealed', 'Shift already has a different sealed handover')
        return get_handover(db, shift_id, handover_id)
    through = facts['watermark']
    deliveries = reconcile_deliveries(shift, through, facts['deliveries'])
    sealed = seal_shift(db, shift_id, handover_id, through)
    return store_handover(db, SealedHandover(sealed.shift_id, sealed.handover_id, sealed.after_sequence,
                                          sealed.through_sequence, [asdict(item) for item in deliveries],
                                          available_editions))
