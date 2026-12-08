from dataclasses import dataclass


@dataclass(frozen=True)
class WithdrawalConclusion:
    edition_id: str
    withdrawal_id: str
    closed: bool
    preserved: bool
    delivery_count: int


def assess_withdrawal(db, edition_id, withdrawal_id):
    count = db.execute('SELECT COUNT(*) FROM deliveries WHERE edition_id = ?', (edition_id,)).fetchone()[0]
    return WithdrawalConclusion(edition_id, withdrawal_id, False, False, count)
