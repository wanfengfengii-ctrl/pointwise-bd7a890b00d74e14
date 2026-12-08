from hashlib import sha256

from hall_http import Problem, json_text
from proof.drafts import current_revision, get_revision
from proof.results import ReviewResult, get_review_result, store_review_result
from proof.sequence import preview_sequence


def preview_revision(db, proof_id, revision):
    draft = get_revision(db, proof_id, revision)
    clips = [preview.for_http() for preview in preview_sequence(db, draft.entries)]
    material = {'proof_id': proof_id, 'revision': revision, 'clips': clips}
    basis = sha256(json_text(material).encode()).hexdigest()
    review = get_review_result(db, proof_id, revision)
    return {**material, 'basis': basis, 'review_state': review.decision if review else 'unreviewed'}


def submit_review(db, proof_id, revision, basis, decision):
    if decision not in ('approved', 'rejected'):
        raise Problem(400, 'invalid_decision', 'Decision must be approved or rejected')
    preview = preview_revision(db, proof_id, revision)
    if current_revision(db, proof_id) != revision or preview['basis'] != basis:
        raise Problem(409, 'review_basis_changed', 'Review must match the current preview and revision')
    return store_review_result(db, ReviewResult(proof_id, revision, basis, decision))


def require_valid_approval(db, proof_id, revision, basis=None):
    draft = get_revision(db, proof_id, revision)
    result = get_review_result(db, proof_id, revision)
    if result is None or result.decision != 'approved' or (basis is not None and basis != result.basis):
        raise Problem(409, 'approval_required', 'An approval for this exact proof revision is required')
    if preview_revision(db, proof_id, revision)['basis'] != result.basis:
        raise Problem(409, 'review_basis_changed', 'The material differs from the approved preview')
    return draft, result
