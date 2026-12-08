from dataclasses import dataclass

from hall_http import Problem, text
from media.clips import ClipReference, get_clip_reference
from media.preview import read_clip_preview


@dataclass(frozen=True)
class SequenceEntry:
    position: int
    reference: ClipReference


def resolve_sequence(db, references):
    if not references:
        raise Problem(400, 'empty_sequence', 'A proof must contain at least one clip')
    entries = []
    seen = set()
    for position, item in enumerate(references, 1):
        if not isinstance(item, dict):
            raise Problem(400, 'invalid_reference', 'Each clip reference must be an object')
        clip_id = text(item, 'clip_id')
        if clip_id in seen:
            raise Problem(400, 'duplicate_clip', 'Clip IDs must be unique within a proof')
        reference = get_clip_reference(db, text(item, 'recording_id'), text(item, 'version'), clip_id)
        entries.append(SequenceEntry(position, reference))
        seen.add(clip_id)
    return tuple(entries)


def preview_sequence(db, entries):
    return [read_clip_preview(db, entry.reference) for entry in entries]
