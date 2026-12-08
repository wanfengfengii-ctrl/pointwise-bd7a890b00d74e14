from dataclasses import dataclass

from hall_http import Problem


@dataclass(frozen=True)
class DeliverySummary:
    request_id: str
    edition_id: str
    clip_id: str
    provenance: dict
    receipt: dict

    @property
    def sequence(self):
        return self.receipt['sequence']


def reconcile_deliveries(shift, watermark, deliveries):
    by_sequence = {}
    by_request = {}
    for fact in deliveries:
        try:
            summary = DeliverySummary(**fact)
            sequence = summary.sequence
            if type(sequence) is not int or not isinstance(summary.provenance, dict):
                raise ValueError('invalid delivery fact')
            if any(not isinstance(value, str) or not value for value in
                   (summary.request_id, summary.edition_id, summary.clip_id, summary.receipt['id'])):
                raise ValueError('missing delivery identity')
        except (TypeError, KeyError, ValueError) as error:
            raise Problem(202, 'delivery_range_pending', 'A delivery fact could not be verified') from error
        if not shift.after_sequence < sequence <= watermark:
            continue
        if (by_sequence.get(sequence, summary) != summary
                or by_request.get(summary.request_id, sequence) != sequence):
            raise Problem(202, 'delivery_range_pending', 'Conflicting formal delivery facts')
        by_sequence[sequence] = summary
        by_request[summary.request_id] = sequence
    return [by_sequence[sequence] for sequence in sorted(by_sequence)]
