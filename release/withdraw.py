from hall_http import PeerUnavailable, Problem, session
from media.source_state import deactivate_source, get_source_state
from release.editions import (get_edition, record_withdrawal_pending, record_withdrawn,
                              withdrawal_record)
from release.queries import list_source_users


def get_withdrawal(db, edition_id, withdrawal_id):
    edition = get_edition(db, edition_id)
    if edition.withdrawal_id != withdrawal_id:
        raise Problem(404, 'withdrawal_missing', 'Withdrawal does not match this edition and number')
    return withdrawal_record(edition)


def _matches_edition(fact, edition_id, withdrawal_id):
    return (isinstance(fact, dict) and fact.get('edition_id') == edition_id
            and fact.get('withdrawal_id') == withdrawal_id and type(fact.get('delivery_count')) is int
            and fact['delivery_count'] >= 0)


def withdraw_edition(path, edition_id, withdrawal_id, query):
    with session(path, write=True) as db:
        withdrawal = record_withdrawal_pending(db, edition_id, withdrawal_id)
    if withdrawal.state == 'withdrawn':
        return withdrawal
    try:
        fact = query(edition_id, withdrawal_id)
    except PeerUnavailable:
        fact = None
    if not _matches_edition(fact, edition_id, withdrawal_id):
        fact = {'edition_id': edition_id, 'withdrawal_id': withdrawal_id,
                'closed': False, 'preserved': False, 'delivery_count': 0}
    with session(path, write=True) as db:
        return record_withdrawn(db, edition_id, withdrawal_id, fact)


def retire_unused_sources(db, edition_id, withdrawal_id):
    withdrawal = get_withdrawal(db, edition_id, withdrawal_id)
    if withdrawal.state != 'withdrawn':
        raise Problem(409, 'withdrawal_pending', 'Cannot retire sources before withdrawal is confirmed')
    edition = get_edition(db, edition_id)
    result = []
    for recording_id in sorted({clip.recording_id for clip in edition.clips}):
        users = list_source_users(db, recording_id)
        state = get_source_state(db, recording_id) if users else deactivate_source(db, recording_id)
        result.append({'recording_id': recording_id, 'state': state, 'active_editions': users})
    return result
