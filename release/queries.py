from hall_http import Problem
from release.editions import get_edition, iter_editions


def get_edition_clip(db, edition_id, clip_id):
    edition = get_edition(db, edition_id)
    if edition.state == 'pending':
        raise Problem(202, 'withdrawal_pending', 'First delivery is awaiting withdrawal verification')
    if edition.state == 'withdrawn':
        raise Problem(409, 'edition_withdrawn', 'Edition is closed to first delivery')
    for reference in edition.clips:
        if reference.clip_id == clip_id:
            return reference
    raise Problem(404, 'edition_clip_missing', f'Edition {edition_id} has no clip {clip_id}')


def list_available_editions(db):
    return [{'edition_id': edition.edition_id, 'proof_id': edition.proof_id,
             'revision': edition.revision, 'clip_ids': [clip.clip_id for clip in edition.clips]}
            for edition in iter_editions(db) if edition.state == 'published']


def list_source_users(db, recording_id):
    return [edition.edition_id for edition in iter_editions(db)
            if edition.state in ('published', 'pending')
            and any(clip.recording_id == recording_id for clip in edition.clips)]
