"""Перевірка підключення до AI:  python check_ai.py
Для кожної моделі: (1) простий запит, (2) запит з інструментом (як у боті). Таймаут 20 с, без повторів."""
import os
import time
from pathlib import Path

for line in (Path(__file__).parent / ".env").read_text(encoding="utf-8").splitlines():
    if "=" in line and not line.strip().startswith("#"):
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"'))
os.environ["LLM_RETRIES"] = "0"

import ai  # noqa: E402

key = os.environ.get("OPENAI_API_KEY") or os.environ.get("ANTHROPIC_API_KEY") or ""
print(f"Провайдер: {ai.PROVIDER}\nURL:       {os.environ.get('OPENAI_BASE_URL', '-')}")
print(f"Ключ:      {key[:6]}…{key[-4:]} (довжина {len(key)})\n" if key else "Ключ:      НЕМАЄ\n")


def err(e):
    body = getattr(e, "body", None)
    msg = (body.get("message") if isinstance(body, dict) else None) or str(e)
    return f"{type(e).__name__} {getattr(e, 'status_code', '')}: {str(msg)[:160]}"


extra = os.environ.get("LLM_TRY_MODELS", "gemini-2.5-flash-lite,gemini-flash-latest,gemini-flash-lite-latest")
models = list(dict.fromkeys([ai.MODEL] + ai.FALLBACK_MODELS + [m.strip() for m in extra.split(",") if m.strip()]))
working = []
for model in models:
    print(f"— {model}")
    t0 = time.time()
    try:
        ai._get_client().chat.completions.create(model=model, max_tokens=20,
                                                 messages=[{"role": "user", "content": "Скажи: ok"}])
        print(f"   простий запит:   ✅ ({time.time() - t0:.1f} с)")
    except Exception as e:  # noqa: BLE001
        print(f"   простий запит:   ❌ {err(e)}")
        continue
    t0 = time.time()
    try:
        data, _ = ai._call_tool_model(model, "Переклади адресу англійською. Відповідай викликом інструмента.",
                                      "Україна, 10030, м. Житомир, вул. Чуднівська, буд. 103", "save_address",
                                      "Зберегти адресу", ai.ADDR_SCHEMA, 2000)
        print(f"   з інструментом:  ✅ {data.get('address_en')} ({time.time() - t0:.1f} с)")
        working.append(model)
    except Exception as e:  # noqa: BLE001
        print(f"   з інструментом:  ❌ {err(e)}")

print("\nПрацюють:", ", ".join(working) if working else "жодна — надішліть цей вивід")
if working and working[0] != ai.MODEL:
    print(f"Порада: у .env постав  LLM_MODEL={working[0]}")
