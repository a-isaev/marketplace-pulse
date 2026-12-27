from decimal import Decimal

import pytest

from src.analytics import analyze, load_csv
from src.models import Thresholds

HEADER = "date,sku,orders,revenue,ad_spend,stock\n"
VALID = "2026-03-01,A,1,1.20,0.12,3\n"


def read(tmp_path, text):
    path = tmp_path / "input.csv"
    path.write_text(text, encoding="utf-8-sig")
    return load_csv(path)


def test_decimal_and_optional_name(tmp_path):
    row, = read(tmp_path, HEADER + VALID)
    assert row.ad_spend == Decimal("0.12")
    assert row.product_name == ""


@pytest.mark.parametrize("text", [
    "",
    HEADER,
    HEADER + VALID * 2,
    HEADER.replace("orders", "stock") + VALID,
    HEADER + VALID.replace("2026-03-01", "2026-02-29"),
    HEADER + VALID.replace("2026-03-01", "20260301"),
    HEADER + VALID.replace("A", " "),
    HEADER + VALID.replace(",1,", ",1.1,"),
    HEADER + VALID.replace(",1,", ",-1,"),
    HEADER + VALID.replace("1.20", "NaN"),
    HEADER + VALID.replace("0.12", "-0.12"),
    HEADER + VALID.replace(",3", ",abc"),
    HEADER + VALID.replace(",3", ""),
    HEADER + VALID.replace(",3", ",3,4"),
])
def test_bad_csv(tmp_path, text):
    with pytest.raises(ValueError):
        read(tmp_path, text)


def test_boundaries_and_thresholds(tmp_path):
    rows = read(tmp_path, HEADER +
                "2026-03-03,A,7,100,15,63\n"
                "2026-03-02,A,11,100,10,70\n"
                "2026-03-01,A,9,100,10,81\n")
    result = analyze(rows)
    metric, = result.metrics
    assert (metric.days, metric.drop, metric.drr) == (7, 30, 15)
    assert [s.kind for s in result.signals] == ["drop"]
    changed = analyze(rows, Thresholds(drop=31, drr=14, days=8))
    assert {s.kind for s in changed.signals} == {"low", "drr"}


def test_incomplete_history_and_missing_final_day(tmp_path):
    result = analyze(read(tmp_path, HEADER +
                          "2026-02-28,A,30,4,0,9\n"
                          "2026-03-01,A,20,4,0,5\n"
                          "2026-03-03,A,1,10000,1500.01,2\n"
                          "2026-03-02,B,1,0,100,0\n"))
    a, b = result.metrics
    assert a.drop is a.days is a.avg_orders is None
    assert b.stock is b.orders is b.drr is None
    assert len(result.warnings) == 2
    assert [(s.sku, s.kind) for s in result.signals] == [("A", "drr")]


@pytest.mark.parametrize("orders, priority", [(0, "Warning"), (1, "Critical")])
def test_stockout_with_zero_baseline(tmp_path, orders, priority):
    result = analyze(read(tmp_path, HEADER +
                          "2026-03-01,A,0,0,0,2\n"
                          "2026-03-02,A,0,0,0,2\n"
                          f"2026-03-03,A,{orders},0,23,0\n"))
    metric, = result.metrics
    assert metric.drop is metric.drr is None
    assert metric.days == (0 if orders else None)
    assert {s.kind: s.priority for s in result.signals} == {
        "out": priority, "no_revenue": "Critical"
    }
