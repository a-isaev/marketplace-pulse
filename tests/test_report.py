from src.advisor import advise
from src.models import Analysis, Metrics, Signal
from src.report import build_report


def test_group_by_highest_priority():
    day = "2026-01-03"
    signals = [
        Signal(id=f"{sku}:{kind}", sku=sku, name="", kind=kind, priority=priority,
               start=day, end=day, values={}, threshold=0, reason=reason)
        for sku, kind, priority, reason in [
            ("SKU-1", "drr", "Warning", "ДРР 23%"),
            ("SKU-2", "drop", "Warning", "Заказы упали на 31%"),
            ("SKU-2", "out", "Critical", "Остаток 0 шт."),
        ]
    ]
    metrics = [
        Metrics(sku=sku, name="", stock=0, orders=0, revenue=0, ad_spend=0,
                avg_orders=None, drop=None, drr=None, days=None)
        for sku in ("SKU-1", "SKU-2", "SKU-3")
    ]
    data = Analysis(day=day, metrics=metrics, signals=signals, warnings=[])
    text = build_report(data, advise(data, False))
    assert text.count("SKU-2") == 1
    assert text.index("SKU-2") < text.index("SKU-1")
    assert "SKU-3" not in text
    assert "Критических — 1" in text and "Требуют проверки — 1" in text
    assert all(s.reason in text for s in signals)
    assert "локальный режим" in text


def test_no_signals_and_missing_data():
    data = Analysis(day="2026-01-03", metrics=[], signals=[], warnings=[])
    advice = advise(data, True)
    assert "отклонений не выявлено" in build_report(data, advice)
    data.warnings.append("SKU-1: пропущена дата")
    report = build_report(data, advice)
    assert "пропущена дата" in report and "🟢" not in report
