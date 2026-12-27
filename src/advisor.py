"""One optional model call. Only reviewed action codes reach the report."""
import json
import os
from pathlib import Path

from .models import Advice, Analysis, Contract, Recommendation

PROMPT = Path(__file__).resolve().parents[1] / "prompts" / "advisor.md"

# The first entry in each group is the offline default.
ACTIONS = {
    "out": {
        "check_stock": "Сверить фактический остаток и доступность товара.",
        "check_delivery": "Уточнить срок ближайшей поставки.",
    },
    "no_revenue": {
        "check_attribution": "Проверить кампании и возможную задержку атрибуции продаж.",
        "check_stats": "Сверить расходы с отчётом по продажам с учётом задержки атрибуции.",
    },
    "drop": {
        "check_availability": "Проверить доступность товара в карточке.",
        "check_price": "Проверить изменения цены и условий акции.",
        "check_visibility": "Проверить видимость карточки и рекламную активность.",
    },
    "drr": {
        "review_ads": "Сопоставить затраты и результаты рекламных кампаний.",
        "check_target": "Уточнить целевую ДРР для категории.",
    },
    "low": {
        "check_delivery": "Уточнить срок ближайшей поставки.",
        "plan_supply": "Сверить остатки и подготовить план пополнения.",
    },
}


class Recommendations(Contract):
    items: list[Recommendation]


def validate_recommendations(analysis: Analysis, items: list[Recommendation]) -> None:
    remaining = {s.id: s.kind for s in analysis.signals}
    for item in items:
        kind = remaining.pop(item.signal_id, None)
        if kind is None or item.action not in ACTIONS[kind]:
            raise ValueError("Неизвестный сигнал, повтор или недопустимое действие")
    if remaining:
        raise ValueError("Для части сигналов отсутствуют рекомендации")


def advise(analysis: Analysis, use_llm: bool) -> Advice:
    usage = {}

    def fallback(reason: str) -> Advice:
        items = [
            Recommendation(signal_id=s.id, action=next(iter(ACTIONS[s.kind])))
            for s in analysis.signals
        ]
        return Advice(items=items, source="fallback", reason=reason, usage=usage)

    if not analysis.signals:
        return fallback("нет сигналов")
    if not use_llm:
        return fallback("локальный режим")
    key = os.getenv("OPENAI_API_KEY", "").strip()
    if not key:
        return fallback("нет ключа OpenAI")

    from openai import APIError, APITimeoutError, OpenAI

    fields = {"id", "sku", "kind", "priority", "values", "threshold"}
    payload = {
        "actions": {s.kind: ACTIONS[s.kind] for s in analysis.signals},
        "signals": [s.model_dump(mode="json", include=fields) for s in analysis.signals],
    }
    try:
        with OpenAI(api_key=key, timeout=20.0, max_retries=0) as client:
            response = client.responses.parse(
                model=os.getenv("OPENAI_MODEL") or "gpt-4.1-mini",
                instructions=PROMPT.read_text(encoding="utf-8"),
                input=json.dumps(payload, ensure_ascii=False),
                text_format=Recommendations,
                store=False,
            )
        if response.usage:
            for field in ("input_tokens", "output_tokens"):
                count = getattr(response.usage, field, None)
                if type(count) is int and count >= 0:
                    usage[field] = count
        if response.status != "completed" or response.output_parsed is None:
            return fallback("OpenAI не вернул полный ответ")
        items = Recommendations.model_validate(response.output_parsed).items
        validate_recommendations(analysis, items)
    except (APITimeoutError, TimeoutError):
        return fallback("истекло время ожидания OpenAI")
    except APIError:
        return fallback("ошибка API OpenAI")
    except (ValueError, TypeError, AttributeError, KeyError):
        return fallback("ответ OpenAI не прошёл проверку")
    except OSError:
        return fallback("не удалось загрузить инструкции OpenAI")
    return Advice(items=items, source="llm", usage=usage)
