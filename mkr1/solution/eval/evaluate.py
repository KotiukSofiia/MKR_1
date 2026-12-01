"""Офлайн-оцінка якості витягу реквізитів: AI (LLM) проти простого regex-базового рішення.

    python eval/evaluate.py --method regex        # працює без ключа
    python eval/evaluate.py --method llm          # потрібен ANTHROPIC_API_KEY (або OPENAI_*)
    python eval/evaluate.py --method llm --repeat 3 --delay 5   # пауза між запитами (ліміт безкоштовного тарифу)

Результати пишуться в ../evidence/eval_<method>.md і .json (лише вигадані дані).
Метрика: частка правильно заповнених полів ПІСЛЯ детермінованої перевірки бота
(тобто так, як це побачить користувач у підсумку).
"""
import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("BOT_TOKEN", "eval")

import bot  # noqa: E402
import ai  # noqa: E402

CASES = json.loads((Path(__file__).parent / "cases.json").read_text(encoding="utf-8"))
EVIDENCE = ROOT.parent / "evidence"
FIELDS = ["name_ua", "name_en", "tax_id", "date", "contract_no", "rate", "address"]


# ------------------------------------------------------------------ базове рішення без AI
def regex_extract(text, today):
    r = {}
    m = re.search(r"([А-ЯІЇЄҐ][а-яіїєґ'’]+\s+[А-ЯІЇЄҐ][а-яіїєґ'’]+\s+[А-ЯІЇЄҐ][а-яіїєґ'’]+(?:ович|евич|івна|ївна|ич|вна))",
                  text)
    r["name_ua"] = m.group(1) if m else None
    m = re.search(r"\b([A-Z][a-z]+ [A-Z][a-z]+)\b", text)
    r["name_en"] = m.group(1) if m else None
    m = re.search(r"(?<!\d)(\d(?:\s?\d){9})(?!\d)", text)
    r["tax_id"] = m.group(1).replace(" ", "") if m else None
    m = re.search(r"\b(\d{2}\.\d{2}\.\d{4})\b", text)
    r["date"] = m.group(1) if m else None
    m = re.search(r"(?:№|договір|contract)\s*№?\s*(\d+/\d+)", text, re.I)
    r["contract_no"] = m.group(1) if m else None
    m = re.search(r"\$\s*(\d+(?:[.,]\d+)?)|(\d+(?:[.,]\d+)?)\s*(?:\$|usd|дол)", text, re.I)
    r["rate"] = (m.group(1) or m.group(2)) if m else None
    m = re.search(r"[^.\n]*\b\d{5}\b[^.\n]*", text)
    r["address_ua"] = m.group(0).strip() if m else None
    r["address_en"] = None
    return r, ai.Usage()


def llm_extract(text, today):
    return ai.extract_candidate(text, today)


# ------------------------------------------------------------------ оцінка
def normalize(raw, text, guard=True):
    """Пропускає «сирий» результат через ту саму валідацію, що й бот.
    guard=True — ще й перевірка «заземлення» (значення має бути в тексті), як у боті."""
    d = {"doc_type": "both"}
    out = {}
    for key in ["name_ua", "name_en", "tax_id", "date", "contract_no", "rate", "address_ua"]:
        v = raw.get(key)
        if v in (None, "", 0) or str(v).strip().lower() in bot.NULLISH:
            out[key] = None
            continue
        val, err = bot.validate(key, v, d)
        if err or (guard and key != "address_ua" and not bot.grounded(key, val, text)):
            val = None
        out[key] = val
    return out


def score(case, got):
    exp = case["expected"]
    res = {}
    for f in FIELDS:
        if f == "address":
            toks = exp["address_tokens"]
            a = (got.get("address_ua") or "").lower()
            res[f] = (not a) if not toks else all(t.lower() in a for t in toks)
        elif f == "tax_id" and exp.get("ipn_should_fail"):
            res[f] = got.get("tax_id") is None  # описка має бути відхилена
        else:
            res[f] = got.get(f) == exp[f]
    return res


def has_value(case_id, f):
    exp = next(c for c in CASES["cases"] if c["id"] == case_id)["expected"]
    return bool(exp["address_tokens"]) if f == "address" else exp.get(f) is not None


def run(method, repeat, delay=0.0):
    fn = regex_extract if method == "regex" else llm_extract
    rows, total = [], ai.Usage()
    for rep in range(repeat):
        for case in CASES["cases"]:
            t0 = time.perf_counter()
            try:
                raw, usage = fn(case["text"], CASES["today"])
                err = None
            except Exception as e:  # noqa: BLE001
                raw, usage, err = {}, ai.Usage(), f"{type(e).__name__}: {e}"
            dt = time.perf_counter() - t0
            total.add(usage)
            got = normalize(raw, case["text"])
            sc = score(case, got)
            sc_raw = score(case, normalize(raw, case["text"], guard=False))
            rows.append({"rep": rep + 1, "id": case["id"], "kind": case["kind"], "score": sc,
                         "ok": sum(sc.values()), "ok_raw": sum(sc_raw.values()), "seconds": round(dt, 2),
                         "tokens_in": usage.tokens_in, "tokens_out": usage.tokens_out,
                         "cost": round(usage.cost, 5), "error": err, "raw": raw, "normalized": got})
            print(f"[{method}] #{case['id']:>2} rep{rep + 1}: {sum(sc.values())}/{len(FIELDS)}  {dt:.1f}s"
                  + (f"  ERROR {err}" if err else ""))
            if delay:
                time.sleep(delay)
    return rows, total


def report(method, rows, total):
    api_err = [r for r in rows if r["error"]]
    rows = [r for r in rows if not r["error"]]
    n = len(rows)
    per_field = {f: sum(r["score"][f] for r in rows) / n for f in FIELDS}
    acc = sum(r["ok"] for r in rows) / (n * len(FIELDS))
    acc_raw = sum(r["ok_raw"] for r in rows) / (n * len(FIELDS))
    perfect_raw = sum(r["ok_raw"] == len(FIELDS) for r in rows) / n
    perfect = sum(r["ok"] == len(FIELDS) for r in rows) / n
    # точність лише на полях, які в тексті Є (порожні поля вгадати легко)
    present = [(r, f) for r in rows for f in FIELDS if has_value(r["id"], f)]
    acc_present = sum(r["score"][f] for r, f in present) / len(present)
    lat = sorted(r["seconds"] for r in rows)
    md = [f"# Оцінка витягу реквізитів — метод `{method}`",
          f"\nМодель: `{ai.PROVIDER}/{ai.MODEL}`" if method == "llm" else "\nБазове рішення: регулярні вирази",
          f"\nЗапитів: **{n + len(api_err)}**, з них успішних **{n}**; помилок API (429/503 безкоштовного тарифу) "
          f"**{len(api_err)}** — вони не враховані в точності  ",
          f"Без перевірок коду (сира відповідь AI): точність по полях **{acc_raw:.1%}**, кейсів без помилок "
          f"**{perfect_raw:.0%}**  ",
          "**AI + перевірки коду (як у боті):**  ",
          f"Точність по полях: **{acc:.1%}**  ",
          f"Точність на полях, що присутні в тексті: **{acc_present:.1%}**  ",
          f"Кейсів без жодної помилки: **{perfect:.0%}**  ",
          f"Латентність: медіана **{lat[n // 2]:.2f} с**, макс {lat[-1]:.2f} с  ",
          f"Токени: {total.tokens_in} in / {total.tokens_out} out · вартість усього **${total.cost:.4f}**, "
          f"на 1 запит **${total.cost / n:.5f}**\n",
          "## Точність по полях\n", "| Поле | Точність |", "|---|---|"]
    md += [f"| {f} | {v:.0%} |" for f, v in per_field.items()]
    md += ["\n## По кейсах\n", "| # | Тип кейсу | " + " | ".join(FIELDS) + " | с | $ |",
           "|---|---|" + "---|" * (len(FIELDS) + 2)]
    for r in rows:
        md.append(f"| {r['id']} | {r['kind']} | " + " | ".join("✅" if r["score"][f] else "❌" for f in FIELDS)
                  + f" | {r['seconds']} | {r['cost']} |")
    EVIDENCE.mkdir(exist_ok=True)
    (EVIDENCE / f"eval_{method}.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    (EVIDENCE / f"eval_{method}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n".join(md[:8]))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--method", choices=["regex", "llm"], default="llm")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--delay", type=float, default=0, help="пауза між запитами, с")
    a = ap.parse_args()
    if a.method == "llm" and not ai.enabled():
        sys.exit("Немає ключа LLM: задай ANTHROPIC_API_KEY у .env")
    report(a.method, *run(a.method, a.repeat, a.delay))
