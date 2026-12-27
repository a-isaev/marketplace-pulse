"""Run from the repository root with python -m src.main."""
import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter

from dotenv import load_dotenv

from .advisor import advise
from .analytics import analyze, load_csv
from .models import Thresholds
from .report import build_report
from .telegram import send_report


def save_result(folder: Path, result: dict) -> None:
    temp = folder / "result.tmp"
    temp.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(folder / "result.json")


def run(csv_path: Path, output: Path, use_llm: bool, send: bool) -> int:
    start = perf_counter()
    thresholds = Thresholds()
    rows = load_csv(csv_path)
    loaded = perf_counter()
    analysis = analyze(rows, thresholds)
    analyzed = perf_counter()
    advice = advise(analysis, use_llm)
    advised = perf_counter()
    report = build_report(analysis, advice)
    rendered = perf_counter()

    folder = output / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    folder.mkdir(parents=True)
    (folder / "report.txt").write_text(report + "\n", encoding="utf-8")
    timings = {
        "csv": loaded - start,
        "analytics": analyzed - loaded,
        "advisor": advised - analyzed,
        "report": rendered - advised,
    }
    result = {
        "thresholds": thresholds.model_dump(mode="json"),
        "analysis": analysis.model_dump(mode="json"),
        "advice": advice.model_dump(mode="json"),
        "report": report,
        "seconds": timings,
        "delivery": "pending" if send else "preview",
    }
    save_result(folder, result)
    print(report)
    print(f"\nРезультаты сохранены в {folder}")
    if send:
        result["delivery"] = send_report(report)
        print("Telegram —", result["delivery"])
    timings["total"] = perf_counter() - start
    try:
        save_result(folder, result)
    except OSError:
        print("Не удалось обновить статус. Перед повтором проверьте доставку.", file=sys.stderr)
        return 1
    return 0 if result["delivery"] in {"sent", "preview"} else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(allow_abbrev=False, description="Marketplace Pulse • утренняя сводка")
    parser.add_argument("--csv", type=Path, default=Path("data/sample.csv"), help="Исходный CSV")
    parser.add_argument("--llm", action="store_true", help="Запросить рекомендации OpenAI")
    parser.add_argument("--send", action="store_true", help="Отправить сводку в Telegram")
    args = parser.parse_args(argv)
    try:
        if args.llm or args.send:
            load_dotenv(".env")
        return run(args.csv, Path("output"), args.llm, args.send)
    except (ValueError, OSError) as exc:
        print(f"Ошибка анализа или сохранения — {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
