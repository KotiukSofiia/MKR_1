"""Журнал запусків без персональних даних — для вимірювання «до/після» (evidence/).

Кожна генерація документів додає рядок у data/runs.csv:
час, хеш користувача, режим (ai/manual), скільки секунд і дій зайняло оформлення,
скільки викликів LLM, токенів і $ витрачено, скільки полів заповнив AI і скільки потім виправили вручну.
"""
import csv
import hashlib
import os
from datetime import datetime
from pathlib import Path

DATA = Path(os.environ.get("DATA_DIR", Path(__file__).parent / "data"))
RUNS = DATA / "runs.csv"
FIELDS = ["ts", "user", "mode", "doc_type", "position_mode", "seconds", "user_actions",
          "ai_calls", "tokens_in", "tokens_out", "cost_usd", "ai_fields", "manual_edits", "ai_errors",
          "docs"]


def user_hash(uid):
    return hashlib.sha256(f"godlike-demo:{uid}".encode()).hexdigest()[:8]


def record(row):
    DATA.mkdir(parents=True, exist_ok=True)
    new = not RUNS.exists()
    with RUNS.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new:
            w.writeheader()
        w.writerow({k: row.get(k, "") for k in FIELDS} | {"ts": datetime.now().isoformat(timespec="seconds")})


def load():
    if not RUNS.exists():
        return []
    with RUNS.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def stats_text():
    rows = load()
    if not rows:
        return "Ще немає жодного запуску."
    out = [f"📊 Усього генерацій: {len(rows)}"]
    for mode, label in (("ai", "🤖 З AI"), ("manual", "📝 Покроково")):
        rs = [r for r in rows if r["mode"] == mode]
        if not rs:
            continue
        avg = lambda k: sum(float(r[k] or 0) for r in rs) / len(rs)  # noqa: E731
        out.append(f"\n{label}: {len(rs)} запусків\n"
                   f"  ⏱ середній час: {avg('seconds'):.0f} с\n"
                   f"  👆 середньо дій користувача: {avg('user_actions'):.1f}\n"
                   f"  ✏️ ручних виправлень: {avg('manual_edits'):.2f}\n"
                   f"  💵 середня вартість: ${avg('cost_usd'):.4f}")
    return "\n".join(out)
