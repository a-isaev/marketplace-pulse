"""Shared pipeline contracts. Rates use percentages, money uses RUB."""
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Thresholds(Contract):
    drop: Decimal = Decimal("30")
    drr: Decimal = Decimal("15")
    days: Decimal = Decimal("7")


class Metrics(Contract):
    sku: str
    name: str
    stock: int | None
    orders: int | None
    revenue: Decimal | None
    ad_spend: Decimal | None
    avg_orders: Decimal | None
    drop: Decimal | None
    drr: Decimal | None
    days: Decimal | None


class Signal(Contract):
    id: str
    sku: str
    name: str
    kind: Literal["out", "no_revenue", "drop", "drr", "low"]
    priority: Literal["Critical", "Warning"]
    start: date
    end: date
    values: dict[str, Decimal]
    threshold: Decimal
    reason: str


class Analysis(Contract):
    day: date
    metrics: list[Metrics]
    signals: list[Signal]
    warnings: list[str]


class Recommendation(Contract):
    signal_id: str
    action: str


class Advice(Contract):
    items: list[Recommendation]
    source: Literal["llm", "fallback"]
    reason: str = ""
    usage: dict[str, int] = {}
