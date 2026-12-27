"""Acceptance checks against hand calculations recorded before analytics."""
import csv
import json
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

import pytest

DATA = Path(__file__).resolve().parents[1] / "data"
CSV = DATA / "sample.csv"
EXPECTED = json.loads((DATA / "expected_signals.json").read_text(encoding="utf-8"))


def test_sample_has_three_consecutive_days_per_sku():
    day = date.fromisoformat(EXPECTED["day"])
    with CSV.open(encoding="utf-8", newline="") as stream:
        keys = [(row["sku"], row["date"]) for row in csv.DictReader(stream)]
    assert len(EXPECTED["signals"]) == 12
    assert len(keys) == 36
    assert set(keys) == {
        (sku, (day - timedelta(days=offset)).isoformat())
        for sku in EXPECTED["signals"]
        for offset in range(3)
    }


def test_full_signal_inventory_and_metrics():
    from src.analytics import analyze, load_csv

    analysis = analyze(load_csv(CSV))
    assert analysis.day.isoformat() == EXPECTED["day"]
    metrics = {m.sku: m for m in analysis.metrics}
    assert len(metrics) == len(analysis.metrics) == 12
    assert set(metrics) == set(EXPECTED["signals"])
    assert sorted((s.sku, s.kind, s.priority) for s in analysis.signals) == sorted(
        (sku, kind, priority)
        for sku, signals in EXPECTED["signals"].items()
        for kind, priority in signals.items()
    )
    for sku, fields in EXPECTED["metrics"].items():
        for name, expected in fields.items():
            value = getattr(metrics[sku], name)
            if isinstance(expected, str):
                ratio = Fraction(expected)
                expected = pytest.approx(
                    Decimal(ratio.numerator) / ratio.denominator, abs=Decimal("1e-12")
                )
            assert value == expected, (sku, name)
