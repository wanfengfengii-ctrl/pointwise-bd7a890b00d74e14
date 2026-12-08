from media.source_state import require_source_online
from proof.review import require_valid_approval
from release.editions import create_edition


def publish_edition(db, edition_id, proof_id, revision, basis=None):
    draft, approval = require_valid_approval(db, proof_id, revision, basis)
    for recording_id in {clip['recording_id'] for clip in draft.manifest()}:
        require_source_online(db, recording_id)
    return create_edition(db, edition_id, draft, approval.basis)
