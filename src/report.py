"""Render only facts from the analysis and locally defined actions."""
from collections import defaultdict

from .advisor import ACTIONS, validate_recommendations
from .models import Advice, Analysis, Signal


def build_report(analysis: Analysis, advice: Advice) -> str:
    validate_recommendations(analysis, advice.items)
    actions = {r.signal_id: r.action for r in advice.items}
    groups: dict[str, list[Signal]] = defaultdict(list)
    for signal in analysis.signals:
        groups[signal.sku].append(signal)

    urgent, review = [], []
    for sku, signals in sorted(groups.items()):
        signals.sort(key=lambda s: s.priority != "Critical")
        first = signals[0]
        title = f"{sku} · {first.name}" if first.name and first.name != sku else sku
        lines = [title]
        for s in signals:
            lines.extend([s.reason, "→ " + ACTIONS[s.kind][actions[s.id]]])
        section = urgent if first.priority == "Critical" else review
        section.append("\n".join(lines))

    count = len(analysis.metrics)
    blocks = [
        f"УТРЕННЯЯ СВОДКА · {analysis.day:%d.%m.%Y}\n"
        f"Товаров в анализе — {count}\n"
        f"🔴 Критических — {len(urgent)}\n🟡 Требуют проверки — {len(review)}"
    ]
    if not analysis.warnings:
        blocks[0] += f"\n🟢 Без отклонений — {count - len(groups)}"
    if urgent:
        blocks.extend(["🔴 СРОЧНО", *urgent])
    if review:
        blocks.extend(["🟡 ПРОВЕРИТЬ", *review])
    if not groups:
        blocks.append("По доступным данным отклонений не выявлено.")
    if analysis.warnings:
        blocks.append("⚠️ Недостаточно данных\n" + "\n".join(analysis.warnings))
    if any(s.kind == "low" for s in analysis.signals):
        blocks.append("Запас в днях оценён по заказам за три дня.")
    if groups:
        source = "OpenAI" if advice.source == "llm" else f"правила ({advice.reason})"
        blocks.append(f"Рекомендации · {source}")
    return "\n\n".join(blocks)
