"""CSV validation and three-day store analytics."""
import csv
import re
from datetime import date
from decimal import Decimal
from pathlib import Path

from pydantic import Field, field_validator

from .models import Analysis, Contract, Metrics, Signal, Thresholds


class DailyRow(Contract):
    date: date
    sku: str = Field(min_length=1)
    product_name: str = ""
    orders: int = Field(ge=0)
    revenue: Decimal = Field(ge=0)
    ad_spend: Decimal = Field(ge=0)
    stock: int = Field(ge=0)

    @field_validator("date", mode="before")
    @classmethod
    def calendar_date(cls, value):
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            raise ValueError("Ожидается YYYY-MM-DD")
        return date.fromisoformat(value)

    @field_validator("orders", "stock", mode="before")
    @classmethod
    def count(cls, value):
        if not re.fullmatch(r"[0-9]+", value):
            raise ValueError("Ожидается целое неотрицательное число")
        return value

    @field_validator("revenue", "ad_spend", mode="before")
    @classmethod
    def money(cls, value):
        if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value):
            raise ValueError("Ожидается неотрицательная сумма")
        return value


def load_csv(path: Path) -> list[DailyRow]:
    rows = []
    seen = set()
    try:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream, strict=True)
            columns = reader.fieldnames or []
            required = set(DailyRow.model_fields) - {"product_name"}
            if len(set(columns)) != len(columns) or set(columns) - {"product_name"} != required:
                raise ValueError("Неверные или повторяющиеся столбцы CSV")
            for raw in reader:
                if None in raw or any(v is None or not v.isprintable() for v in raw.values()):
                    raise ValueError(f"CSV, строка {reader.line_num}: нарушена структура")
                try:
                    row = DailyRow.model_validate({k: v.strip() for k, v in raw.items()})
                except ValueError:
                    raise ValueError(f"CSV, строка {reader.line_num}: некорректные данные") from None
                key = (row.sku, row.date)
                if key in seen:
                    raise ValueError(f"CSV, строка {reader.line_num}: повтор SKU и даты")
                seen.add(key)
                rows.append(row)
    except (OSError, UnicodeError, csv.Error):
        raise ValueError("Не удалось прочитать CSV в кодировке UTF-8") from None
    if not rows:
        raise ValueError("В CSV нет данных")
    return rows


def _display(value: Decimal, threshold: Decimal) -> str:
    rounded = f"{value:.2f}".rstrip("0").rstrip(".")
    # Keep a visible distinction when rounding would hide a threshold crossing.
    if value > threshold and Decimal(rounded) <= threshold:
        return f">{threshold}"
    if value < threshold and Decimal(rounded) >= threshold:
        return f"<{threshold}"
    return rounded


def _calculate(history: list[DailyRow], day: date, limits: Thresholds, result: Analysis):
    latest = history[-1]
    sku, name = latest.sku, latest.product_name
    current = latest if latest.date == day else None
    metric = Metrics(
        sku=sku, name=name,
        stock=current.stock if current else None,
        orders=current.orders if current else None,
        revenue=current.revenue if current else None,
        ad_spend=current.ad_spend if current else None,
        avg_orders=None, drop=None, drr=None, days=None,
    )
    result.metrics.append(metric)
    if not current:
        result.warnings.append(f"{sku}: нет данных за {day.isoformat()}")
        return

    # Only use the last three calendar days. Never turn missing days into zeros.
    window = [row for row in history if (day - row.date).days < 3]
    total = sum(row.orders for row in window)

    def signal(kind, reason, threshold, *, critical=False, daily=False, **values):
        result.signals.append(Signal(
            id=f"{sku}:{kind}", sku=sku, name=name, kind=kind,
            priority="Critical" if critical else "Warning",
            start=day if daily else window[0].date, end=day,
            values=values, threshold=threshold, reason=reason,
        ))

    if current.stock == 0:
        signal("out", "Остаток — 0 шт.", 0, critical=total > 0, stock=0, recent_orders=total)

    spend, revenue = current.ad_spend, current.revenue
    if revenue:
        metric.drr = spend * 100 / revenue
        if metric.drr > limits.drr:
            signal("drr", f"ДРР — {_display(metric.drr, limits.drr)}% при пороге {limits.drr}%.",
                   limits.drr, daily=True, drr=metric.drr, ad_spend=spend, revenue=revenue)
    elif spend:
        signal("no_revenue", f"Реклама — {spend} ₽ при нулевой выручке.", 0,
               critical=True, daily=True, ad_spend=spend, revenue=0)

    if len(window) < 3:
        result.warnings.append(f"{sku}: для динамики и обеспеченности нужны 3 дня подряд")
        return

    metric.avg_orders = Decimal(total) / 3
    baseline = Decimal(total - current.orders) / 2
    if baseline:
        metric.drop = (baseline - current.orders) * 100 / baseline
        if metric.drop >= limits.drop:
            signal("drop", f"Заказы снизились на {_display(metric.drop, limits.drop)}%.",
                   limits.drop, drop=metric.drop, orders=current.orders, baseline=baseline)
    if total:
        # Divide once to avoid rounding the average before comparing with the limit.
        metric.days = Decimal(current.stock * 3) / total
        if current.stock and metric.days < limits.days:
            signal("low", f"Запас примерно на {_display(metric.days, limits.days)} дн.",
                   limits.days, days=metric.days, stock=current.stock, avg_orders=metric.avg_orders)


def analyze(rows: list[DailyRow], thresholds: Thresholds = Thresholds()) -> Analysis:
    if not rows:
        raise ValueError("Нет данных для анализа")
    by_sku: dict[str, list[DailyRow]] = {}
    for row in rows:
        by_sku.setdefault(row.sku, []).append(row)
    day = max(row.date for row in rows)
    result = Analysis(day=day, metrics=[], signals=[], warnings=[])
    for sku in sorted(by_sku):
        history = sorted(by_sku[sku], key=lambda row: row.date)
        _calculate(history, day, thresholds, result)
    return result
