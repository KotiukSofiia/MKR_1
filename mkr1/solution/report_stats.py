"""Зведення по всіх прогонах бота -> ../evidence/stats.md і копія runs.csv.
Запуск перед здачею:  python report_stats.py"""
import csv
import shutil
import statistics as st
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RUNS = ROOT / "data" / "runs.csv"
EV = ROOT.parent / "evidence"
rows = list(csv.DictReader(RUNS.open(encoding="utf-8"))) if RUNS.exists() else []
EV.mkdir(exist_ok=True)
if RUNS.exists():
    shutil.copy(RUNS, EV / "runs.csv")

DOC = {"nda": "NDA", "both": "NDA + Договір", "contract": "Договір"}
md = ["# Статистика використання бота (автоматично з runs.csv)", "",
      "Журнал не містить персональних даних: лише час, кількість дій, AI-виклики, токени й вартість.", ""]
if not rows:
    md.append("Прогонів ще немає.")
else:
    days = sorted({r["ts"][:10] for r in rows})
    md += [f"Усього прогонів: **{len(rows)}** за {len(days)} дн. ({days[0]} — {days[-1]})", "",
           "| Документи | Прогонів | Медіана часу, с | Медіана дій | AI-викликів (сер.) | Токенів (сер.) | $ за прогін (сер.) |",
           "|---|---|---|---|---|---|---|"]
    for k, label in DOC.items():
        rs = [r for r in rows if r["doc_type"] == k]
        if not rs:
            continue
        f = lambda c: [float(r[c] or 0) for r in rs]  # noqa: E731
        tok = [a + b for a, b in zip(f("tokens_in"), f("tokens_out"))]
        md.append(f"| {label} | {len(rs)} | {st.median(f('seconds')):.0f} | {st.median(f('user_actions')):.0f} | "
                  f"{st.mean(f('ai_calls')):.1f} | {st.mean(tok):.0f} | {st.mean(f('cost_usd')):.5f} |")
    errs = sum(int(r["ai_errors"] or 0) for r in rows)
    edits = sum(int(r["manual_edits"] or 0) for r in rows)
    md += ["", f"Помилок AI (503/таймаут, оброблено fallback-ом): **{errs}** · ручних виправлень у підсумку: **{edits}**",
           "", "## Усі прогони", "", "| Час | Документи | Режим | Позиція | с | Дій | AI-викл. | Токени | $ |",
           "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        md.append(f"| {r['ts'].replace('T', ' ')} | {DOC.get(r['doc_type'], r['doc_type'])} | {r['mode']} | "
                  f"{r['position_mode']} | {r['seconds']} | {r['user_actions']} | {r['ai_calls']} | "
                  f"{int(r['tokens_in'] or 0) + int(r['tokens_out'] or 0)} | {r['cost_usd']} |")
(EV / "stats.md").write_text("\n".join(md) + "\n", encoding="utf-8")
print("\n".join(md[:12]))
print(f"\nЗбережено: {EV / 'stats.md'}")
