from decimal import Decimal
from types import SimpleNamespace

from app.signals.confidence import confidence_score
from tests.utils import indicators


def test_confidence_score_labels_valid_signal() -> None:
    score, label, raw = confidence_score(
        "LONG",
        indicators(),
        SimpleNamespace(liquidity_score=Decimal("80"), regime_score=Decimal("75")),
    )
    assert score >= 65
    assert label in {"VALID", "STRONG"}
    assert raw > 0
