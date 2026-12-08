from base64 import b64encode
from dataclasses import asdict, dataclass

from media.clips import ClipReference
from media.recordings import read_recording_samples
from media.sample_bytes import encode_sample_bytes


@dataclass(frozen=True)
class ClipPreview:
    reference: ClipReference
    samples: list[int]
    audio: bytes

    def for_http(self):
        return {'provenance': asdict(self.reference), 'samples': self.samples,
                'audio_base64': b64encode(self.audio).decode('ascii')}


def read_clip_preview(db, reference):
    original = read_recording_samples(db, reference.recording_id, reference.version)
    samples = original[reference.start:reference.stop]
    return ClipPreview(reference, samples, encode_sample_bytes(samples))
