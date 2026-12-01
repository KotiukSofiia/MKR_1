"""DocsBot (публічна демо-версія для МКР): генерація NDA та Договору про надання послуг з AI.

Відмінності від робочої (приватної) версії:
  * бот публічний — ALLOWED_USERS можна не заповнювати (тоді діє ліміт AI-запитів на добу);
  * шаблони документів і компанія ВИГАДАНІ (ТОВ «Демо Хостинг»), позначені як «ДЕМО-ЗРАЗОК»;
  * збереження нових позицій у публічному режимі вимкнене.
"""
import asyncio
import html
import json
import logging
import os
import re
import subprocess
import tempfile
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from telegram import InlineKeyboardButton as Btn, InlineKeyboardMarkup as Kb, Update
from telegram.ext import (Application, CallbackQueryHandler, CommandHandler,
                          ContextTypes, MessageHandler, filters)

BASE = Path(__file__).parent


def load_env():
    env = BASE / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"'))


load_env()

import ai  # noqa: E402  (після load_env, бо читає змінні середовища)
import metrics  # noqa: E402
import text_utils as tu  # noqa: E402
from docfill import fill  # noqa: E402

TEMPLATES = BASE / "templates"
POSITIONS_FILE = BASE / "positions.json"
TZ = ZoneInfo("Europe/Kyiv")
TOKEN = os.environ.get("BOT_TOKEN", "")
ALLOWED = {int(x) for x in os.environ.get("ALLOWED_USERS", "").replace(" ", "").split(",") if x}
PUBLIC = not ALLOWED
SEND_PDF = os.environ.get("SEND_PDF", "0") == "1"
STRICT_IPN = os.environ.get("STRICT_IPN", "1") == "1"
AI_DAILY_LIMIT = int(os.environ.get("AI_DAILY_LIMIT", "40"))
MAC_SOFFICE = "/Applications/LibreOffice.app/Contents/MacOS/soffice"
SOFFICE = MAC_SOFFICE if os.path.exists(MAC_SOFFICE) else "soffice"

logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)  # не пишемо в лог URL з токеном
log = logging.getLogger("docsbot")

def load_positions():
    return json.loads(POSITIONS_FILE.read_text(encoding="utf-8"))


def save_position(pos):
    data = load_positions()
    data.append(pos)
    POSITIONS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


# ---------------------------------------------------------------- кроки анкети
DOC_TYPES = {"nda": "Тільки NDA", "both": "NDA + Договір", "contract": "Тільки Договір"}
GENDERS = {"f": "Жінка", "m": "Чоловік"}


def needs_contract(d):
    return d.get("doc_type") in ("both", "contract")


def free_position(d):
    return needs_contract(d) and d.get("position") in ("custom", "ai")


def is_ai_position(d):
    return needs_contract(d) and d.get("position") == "ai"


def ai_intake(d):
    """Крок «все одним повідомленням» — лише якщо користувач сам натиснув кнопку 🤖."""
    return ai.enabled() and d.get("_want_ai")


def opt_save(d):
    return free_position(d) and not d.get("_editing_any") and not PUBLIC


# key, підпис у підсумку, питання, умова показу
STEPS = [
    ("doc_type", "Документи", "Які документи потрібні?", None),
    ("intake", "Спосіб введення",
     "🤖 <b>Надішли всі дані кандидата одним повідомленням у довільній формі</b> — AI сам розбере ПІБ, "
     "адресу, ІПН, ставку тощо (можна просто переслати повідомлення кандидата).\n"
     "Чого не вистачить — бот допитає покроково.", ai_intake),
    ("date", "Дата", "📅 Дата документа (ДД.ММ.РРРР) або натисни «Сьогодні»:", None),
    ("name_ua", "ПІБ (укр)", "👤 ПІБ кандидата українською\n<i>Прізвище Ім'я По батькові</i>", None),
    ("name_en", "Name (EN)", "🔤 Ім'я та прізвище англійською (як у закордонному паспорті).\n"
                             "Натисни варіант (офіційна транслітерація) або введи свій:", None),
    ("gender", "Стать", "⚧ Стать кандидата:", None),
    ("address_ua", "Адреса (укр)", "🏠 Адреса проживання українською\n"
                                   "<i>Україна, 79005, Львівська область, м. Львів, вул. Зелена, буд. 12</i>",
     None),
    ("address_en", "Address (EN)", "🏠 Адреса англійською — натисни варіант або введи свою:", None),
    ("tax_id", "ІПН", "🆔 Ідентифікаційний номер (ІПН/РНОКПП, 10 цифр):", None),
    ("contract_no", "№ договору", "📄 Номер договору (наприклад, 17/11):", needs_contract),
    ("rate", "Ставка", "💵 Ставка в доларах США за годину (наприклад 3 або 3.50):", needs_contract),
    ("position", "Позиція", "💼 Позиція та обов'язки — обери готову або додай нову:", needs_contract),
    ("position_desc", "Опис посади", "🤖 Опиши посаду своїми словами (1–3 речення) — AI складе назву "
                                     "послуг і перелік обов'язків українською й англійською:", is_ai_position),
    ("subject_ua", "Позиція (укр)", "✍️ Назва послуг українською — підставиться у фразу «надати Компанії "
                                    "послуги …»\n<i>Адміністрування надійності систем</i>", free_position),
    ("subject_en", "Position (EN)", "✍️ Те саме англійською — «to provide the Company with … services»\n"
                                    "<i>Systems Reliability Administration</i>", free_position),
    ("services_ua", "Обов'язки (укр)", "📋 Послуги включають (обов'язки) українською — <b>кожен пункт з "
                                       "нового рядка</b> (тире та ; в кінці бот поставить сам):", free_position),
    ("services_en", "Duties (EN)", "📋 Те саме англійською — кожен пункт з нового рядка, "
                                   "в тому ж порядку:", free_position),
    ("save_title", "Зберегти позицію", "💾 Зберегти цю позицію, щоб наступного разу обирати її кнопкою? "
                                       "Надішли назву позиції або натисни кнопку.", opt_save),
]
STEP = {s[0]: s for s in STEPS}
CLEARS = {
    "name_ua": ["name_en"],
    "address_ua": ["address_en"],
    "position": ["position_desc", "subject_ua", "subject_en", "services_ua", "services_en", "_title"],
    "position_desc": ["subject_ua", "subject_en", "services_ua", "services_en", "_title"],
}
TEXT_ONLY_BUTTONS = ("doc_type", "gender", "position")


def applicable(d, key):
    cond = STEP[key][3]
    return cond is None or cond(d)


def next_missing(d):
    for key, *_ in STEPS:
        if applicable(d, key) and key not in d:
            return key
    return None


def keyboard_for(key, d):
    if key == "doc_type":
        return Kb([[Btn(v, callback_data=f"set:doc_type:{k}")] for k, v in DOC_TYPES.items()])
    if key == "intake":
        return Kb([[Btn("📝 Ні, вводити покроково", callback_data="set:intake:manual")]])
    if key == "date":
        today = datetime.now(TZ).strftime("%d.%m.%Y")
        rows = [[Btn(f"Сьогодні ({today})", callback_data=f"set:date:{today}")]]
        if ai.enabled() and "intake" not in d and not d.get("_editing_any"):
            rows.append([Btn("🤖 Вставити всі дані одним повідомленням", callback_data="aiall")])
        return Kb(rows)
    if key == "name_en":
        sug = tu.name_en_suggestion(d["name_ua"])
        return Kb([[Btn(f"✅ {sug}", callback_data="set:name_en:__suggested__")]])
    if key == "gender":
        return Kb([[Btn(v, callback_data=f"set:gender:{k}") for k, v in GENDERS.items()]])
    if key == "address_en" and d.get("_addr_sug"):
        return Kb([[Btn("✅ Варіант AI (вище)", callback_data="set:address_en:__suggested__")]])
    if key == "position":
        rows = [[Btn(p["title"], callback_data=f"set:position:{i}")] for i, p in enumerate(load_positions())]
        if ai.enabled():
            if d.get("_hint"):
                rows.append([Btn("🤖 Скласти за описом з повідомлення", callback_data="poshint")])
            rows.append([Btn("🤖 Нова — описати, AI складе обов'язки", callback_data="set:position:ai")])
        rows.append([Btn("✍️ Нова — ввести вручну", callback_data="set:position:custom")])
        return Kb(rows)
    if key == "save_title":
        rows = []
        if d.get("_title"):
            rows.append([Btn(f"💾 «{d['_title']}»", callback_data="set:save_title:__title__")])
        rows.append([Btn("Не зберігати", callback_data="set:save_title:-")])
        return Kb(rows)
    return None


# ---------------------------------------------------------------- валідація
def validate(key, text, d):
    """Повертає (значення, помилка)."""
    t = str(text).strip()
    if not t:
        return None, "Порожнє значення."
    if key == "date":
        dt = tu.parse_date(t)
        return (dt.strftime("%d.%m.%Y"), None) if dt else (None, "Формат дати: ДД.ММ.РРРР, напр. 18.11.2026")
    if key == "name_ua":
        parts = t.split()
        if len(parts) < 2:
            return None, "Потрібно щонайменше прізвище та ім'я."
        if any("a" <= c.lower() <= "z" for c in t):
            return None, "ПІБ має бути кирилицею."
        return " ".join("-".join(x[:1].upper() + x[1:].lower() for x in p.split("-")) for p in parts), None
    if key == "name_en":
        if any("а" <= c.lower() <= "я" or c.lower() in "іїєґ" for c in t):
            return None, "Тут потрібна латиниця."
        return " ".join(t.split()), None
    if key == "tax_id":
        digits = t.replace(" ", "")
        if not (digits.isdigit() and len(digits) == 10):
            return None, "ІПН — це рівно 10 цифр."
        if STRICT_IPN and not tu.ipn_check(digits):
            return None, "Контрольна цифра ІПН не сходиться — перевір, чи немає описки."
        return digits, None
    if key == "rate":
        m = tu.parse_money(t)
        if not m or m == (0, 0):
            return None, "Введи число, наприклад 3 або 3.50"
        return f"{m[0]}.{m[1]:02d}", None
    if key in ("services_ua", "services_en"):
        items = tu.clean_services(t)
        if not items:
            return None, "Потрібен хоча б один пункт."
        return items, None
    if key in ("address_ua", "address_en") and len(t) < 10:
        return None, "Адреса закоротка."
    return t, None


NULLISH = {"null", "none", "nan", "-", "—", "n/a", "немає", "невідомо"}
_DATE_HINT = re.compile(r"\d{1,2}[./-]\d{1,2}[./-]\d{2,4}|сьогодн|завтра|післязавтра|today|tomorrow", re.I)


def grounded(key, val, text):
    """Перевірка «заземлення»: значення від AI має реально бути у вихідному тексті.
    Ловить типові галюцинації: дата «сьогодні», якої в тексті не було; вигадана транслітерація
    імені; номер договору чи ставка, яких ніхто не називав."""
    t = text.lower()
    if key == "name_en":
        return all(w.lower() in t for w in re.findall(r"[A-Za-z]+", str(val)))
    if key == "contract_no":
        return str(val).lower().lstrip("№ ").strip() in t
    if key == "date":
        return bool(_DATE_HINT.search(text))
    if key == "tax_id":
        return str(val) in re.sub(r"\s", "", text)
    if key == "rate":
        nums = {float(n.replace(",", ".")) for n in re.findall(r"\d+(?:[.,]\d+)?", text)}
        return float(val) in nums
    return True


def autofill(d, meta):
    """Детерміновані «інструменти»: стать з по батькові або з ІПН."""
    if "gender" not in d and d.get("name_ua"):
        g = tu.gender_from_patronymic(d["name_ua"])
        if g is None and d.get("tax_id") and tu.ipn_check(d["tax_id"]):
            g = tu.ipn_gender(d["tax_id"])
        if g:
            d["gender"] = g
            meta["auto"].add("gender")


def consistency_warnings(d):
    w = []
    if d.get("tax_id") and d.get("gender") and tu.ipn_check(d["tax_id"]):
        if tu.ipn_gender(d["tax_id"]) != d["gender"]:
            w.append("Стать не збігається з ІПН (9-та цифра) — перевір ІПН або стать.")
        age = (datetime.now(TZ).date() - tu.ipn_birthdate(d["tax_id"])).days // 365
        if age < 18:
            w.append(f"За ІПН кандидату {age} р. — договір з неповнолітнім потребує згоди батьків.")
    if d.get("address_ua") and d.get("address_en"):
        nu, ne = re.findall(r"\d+", d["address_ua"]), re.findall(r"\d+", d["address_en"])
        if sorted(nu) != sorted(ne):
            w.append(f"Цифри в адресі EN ({', '.join(ne) or '—'}) не збігаються з укр. "
                     f"({', '.join(nu) or '—'}) — перевір індекс і номер будинку.")
    if free_position(d) and d.get("services_ua") and d.get("services_en") and \
            len(d["services_ua"]) != len(d["services_en"]):
        w.append("Кількість пунктів послуг укр/англ не збігається.")
    return w


# ---------------------------------------------------------------- підсумок
def display(key, d):
    v = d.get(key)
    if key == "doc_type":
        return DOC_TYPES[v]
    if key == "intake":
        return {"ai": "🤖 AI з вільного тексту", "manual": "Покроково"}.get(v, v)
    if key == "gender":
        return GENDERS[v]
    if key == "rate":
        return f"${v}/год"
    if key == "position":
        return {"custom": "Інша (вручну)", "ai": "Інша (склав AI)"}.get(v) or load_positions()[int(v)]["title"]
    if key in ("services_ua", "services_en"):
        return "\n" + "\n".join(f"   - {s}" for s in v)
    if key == "save_title":
        return "ні" if v == "-" else v
    return v


def summary(d, meta):
    lines = ["<b>Перевір дані:</b>  (🤖 — заповнено автоматично)\n"]
    for key, label, *_ in STEPS:
        if applicable(d, key) and key in d and key not in ("intake", "save_title"):
            mark = " 🤖" if key in meta["auto"] else ""
            lines.append(f"<b>{label}{mark}:</b> {html.escape(str(display(key, d)))}")
    for w in consistency_warnings(d):
        lines.append(f"\n⚠️ {html.escape(w)}")
    if meta.get("notes"):
        lines.append(f"\n💬 <i>AI: {html.escape(meta['notes'])}</i>")
    kb = Kb([
        [Btn("✅ Згенерувати", callback_data="gen")],
        [Btn("✏️ Змінити поле", callback_data="editmenu")],
        [Btn("🔄 Почати заново", callback_data="restart")],
    ])
    return "\n".join(lines), kb


def edit_menu(d):
    keys = [k for k, *_ in STEPS if applicable(d, k) and k in d and k not in ("save_title", "intake")]
    rows, row = [], []
    for k in keys:
        row.append(Btn(STEP[k][1], callback_data=f"edit:{k}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([Btn("⬅️ Назад", callback_data="back")])
    return Kb(rows)


# ---------------------------------------------------------------- генерація
def build_values(d):
    dt = tu.parse_date(d["date"])
    fem = d["gender"] == "f"
    v = {
        "DATE_NUM": tu.date_num(dt), "DATE_UA": tu.date_ua(dt), "DATE_EN": tu.date_en(dt),
        "NAME_UA": d["name_ua"], "NAME_EN": d["name_en"], "SHORT_UA": tu.short_name_ua(d["name_ua"]),
        "CITIZEN_UA": "громадянка" if fem else "громадянин",
        "CITIZEN_INSTR_UA": "громадянкою" if fem else "громадянином",
        "WHICH_UA": "яка" if fem else "який",
        "ADDRESS_UA": d["address_ua"], "ADDRESS_EN": d["address_en"], "TAX_ID": d["tax_id"],
    }
    lists = {}
    if needs_contract(d):
        dl, c = tu.parse_money(d["rate"])
        pos = d if free_position(d) else load_positions()[int(d["position"])]
        v.update({
            "CONTRACT_NO": d["contract_no"],
            "RATE_UA": tu.money_ua(dl, c), "RATE_EN": tu.money_en(dl, c),
            "SUBJECT_UA": pos["subject_ua"], "SUBJECT_EN": pos["subject_en"],
        })
        su = [s.rstrip(";.") for s in pos["services_ua"]]
        se = [s.rstrip(";.") for s in pos["services_en"]]
        lists = {"SERVICES_UA": [f"- {s}{';' if i < len(su) - 1 else '.'}" for i, s in enumerate(su)],
                 "SERVICES_EN": [f"- {s}{';' if i < len(se) - 1 else '.'}" for i, s in enumerate(se)]}
    return v, lists


def generate(d, outdir):
    values, lists = build_values(d)
    slug = tu.file_slug(d["name_en"])
    files, jobs = [], []
    if d["doc_type"] in ("nda", "both"):
        jobs.append(("NDA_template.docx", f"NDA_DEMO_{slug}.docx"))
    if needs_contract(d):
        jobs.append(("Contract_template.docx", f"Contract_DEMO_{slug}.docx"))
    for tpl, name in jobs:
        out = Path(outdir) / name
        left = fill(TEMPLATES / tpl, out, values, lists)
        if left:
            log.warning("Незаповнені поля у %s: %s", name, left)
        files.append(out)
        if SEND_PDF:
            try:
                subprocess.run([SOFFICE, "--headless", "--convert-to", "pdf", "--outdir", outdir, str(out)],
                               check=True, timeout=120, capture_output=True)
                files.append(out.with_suffix(".pdf"))
            except Exception as e:  # noqa: BLE001
                log.error("PDF не створено: %s", e)
    return files


# ---------------------------------------------------------------- стан сесії
def new_session(ctx):
    ctx.user_data.clear()
    ctx.user_data["form"] = {}
    ctx.user_data["meta"] = {"t0": time.time(), "actions": 0, "usage": ai.Usage(), "auto": set(),
                             "edits": 0, "ai_errors": 0, "notes": None}


def session(ctx):
    if "meta" not in ctx.user_data:
        new_session(ctx)
    return ctx.user_data["form"], ctx.user_data["meta"]


def ai_quota_ok(ctx, uid):
    """Публічний режим: не більше AI_DAILY_LIMIT викликів LLM на користувача на добу (захист бюджету)."""
    if not PUBLIC:
        return True
    today = datetime.now(TZ).strftime("%Y-%m-%d")
    q = ctx.bot_data.setdefault("quota", {}).setdefault(uid, {"day": today, "n": 0})
    if q["day"] != today:
        q.update(day=today, n=0)
    if q["n"] >= AI_DAILY_LIMIT:
        return False
    q["n"] += 1
    return True


async def run_ai(ctx, msg, fn, *args):
    uid = msg.chat_id
    """Виклик LLM у окремому потоці з обробкою помилок і обліком токенів."""
    d, meta = session(ctx)
    if not ai_quota_ok(ctx, uid):
        await msg.reply_text(f"⏳ Ліміт AI-запитів на сьогодні ({AI_DAILY_LIMIT}) вичерпано — продовжуємо вручну.")
        return None
    await ctx.bot.send_chat_action(msg.chat_id, "typing")
    try:
        data, usage = await asyncio.to_thread(fn, *args)
        meta["usage"].add(usage)
        log.info("AI %s: %s", fn.__name__, usage.log[-1])
        return data
    except Exception as e:  # noqa: BLE001
        meta["ai_errors"] += 1
        log.error("AI помилка (%s): %s: %s", fn.__name__, type(e).__name__, str(e)[:400])
        if fn is ai.translate_address:
            await msg.reply_text("⚠️ Не вдалося отримати переклад адреси від AI — введи англійською вручну.")
        else:
            await msg.reply_text("⚠️ AI зараз недоступний — продовжимо покроково.")
        return None


# ---------------------------------------------------------------- хендлери
def allowed(update: Update):
    return PUBLIC or (update.effective_user and update.effective_user.id in ALLOWED)


async def ask(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    d, meta = session(ctx)
    msg = update.effective_message
    autofill(d, meta)
    key = next_missing(d)
    if key is None:
        d.pop("_editing_any", None)
        ctx.user_data["step"] = None
        text, kb = summary(d, meta)
        await msg.reply_html(text, reply_markup=kb)
        return
    ctx.user_data["step"] = key
    question = STEP[key][2]
    if key == "address_en" and ai.enabled() and not d.get("_addr_sug"):
        res = await run_ai(ctx, msg, ai.translate_address, d["address_ua"])
        if res and res.get("address_en"):
            d["_addr_sug"] = res["address_en"]
            if sorted(re.findall(r"\d+", d["address_ua"])) != sorted(re.findall(r"\d+", res["address_en"])):
                question += "\n⚠️ <i>Цифри у варіанті AI відрізняються від укр. адреси — перевір індекс.</i>"
    if key == "address_en" and d.get("_addr_sug"):
        question += f"\n\n🤖 <code>{html.escape(d['_addr_sug'])}</code>"
    if key == "position" and d.get("_hint"):
        question += f"\n\n💡 З повідомлення: <i>{html.escape(d['_hint'])}</i>"
    await msg.reply_html(question, reply_markup=keyboard_for(key, d))


async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        await update.message.reply_text(f"⛔ Немає доступу. Твій Telegram ID: {update.effective_user.id}")
        return
    new_session(ctx)
    note = ("\n\nℹ️ <b>Демо-версія:</b> документи формуються на шаблонах вигаданої компанії "
            "ТОВ «ДЕМО ХОСТИНГ» і не мають юридичної сили. Введені дані бот не зберігає.") if PUBLIC else ""
    await update.message.reply_html(
        "Привіт! Згенерую <b>NDA</b> та/або <b>Договір</b> для кандидата.\n"
        "/new — нові документи, /cancel — скасувати, /stats — статистика, /help — довідка." + note)
    await ask(update, ctx)


async def help_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_html(
        "<b>Як це працює</b>\n"
        "1. Обираєш тип документів.\n"
        "2. Надсилаєш дані кандидата <b>одним повідомленням у будь-якому вигляді</b> — AI витягує поля.\n"
        "3. Код перевіряє ІПН (контрольна сума), дату, ставку; транслітерує ПІБ за КМУ №55; "
        "визначає стать з по батькові/ІПН.\n"
        "4. Бот питає лише те, чого бракує, показує підсумок — будь-яке поле можна змінити.\n"
        "5. Отримуєш готові .docx.\n\n"
        f"AI: {'✅ ' + ai.PROVIDER + ' / ' + ai.MODEL if ai.enabled() else '❌ вимкнено (лише покроково)'}")


async def cancel(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data.clear()
    await update.message.reply_text("Скасовано. /new — почати заново.")


async def myid(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(f"Твій Telegram ID: {update.effective_user.id}")


async def stats(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    await update.message.reply_text(metrics.stats_text())


def apply_value(ctx, key, value):
    d, meta = session(ctx)
    d[key] = value
    meta["auto"].discard(key)
    if key == "position":
        for k in CLEARS["position"]:
            d.pop(k, None)
    if key == "save_title" and value != "-":
        save_position({"title": value, "subject_ua": d["subject_ua"], "subject_en": d["subject_en"],
                       "services_ua": d["services_ua"], "services_en": d["services_en"]})


async def do_intake(update: Update, ctx, text):
    """Головна AI-функція: вільний текст -> структуровані поля -> детермінована перевірка."""
    d, meta = session(ctx)
    msg = update.effective_message
    today = datetime.now(TZ).strftime("%d.%m.%Y (%A)")
    res = await run_ai(ctx, msg, ai.extract_candidate, text, today)
    if res is None:
        d["intake"] = "manual"
        return await ask(update, ctx)
    d["intake"] = "ai"
    got, rejected = [], []
    mapping = ["name_ua", "name_en", "address_ua", "address_en", "tax_id", "date"]
    if needs_contract(d):
        mapping += ["contract_no", "rate"]
    for key in mapping:
        raw = res.get(key)
        if raw in (None, "", 0) or str(raw).strip().lower() in NULLISH:
            continue
        val, err = validate(key, raw, d)
        if err:
            rejected.append(f"{STEP[key][1]}: «{raw}» — {err}")
            continue
        if not grounded(key, val, text):
            continue  # AI «додумав» значення, якого немає в тексті — краще спитати
        d[key] = val
        meta["auto"].add(key)
        got.append(STEP[key][1])
    if "address_en" in d:
        d["_addr_sug"] = d["address_en"]
    meta["notes"] = res.get("notes")
    if needs_contract(d) and res.get("position_hint"):
        d["_hint"] = res["position_hint"][:300]
    lines = [f"🤖 Розпізнано полів: <b>{len(got)}</b> — {html.escape(', '.join(got)) or '—'}"]
    if rejected:
        lines.append("❗ Не пройшли перевірку (введи вручну):\n" +
                     "\n".join(f"  • {html.escape(r)}" for r in rejected))
    await msg.reply_html("\n".join(lines))
    await ask(update, ctx)


async def do_position(update: Update, ctx, description):
    d, meta = session(ctx)
    res = await run_ai(ctx, update.effective_message, ai.generate_position, description)
    if not res:
        d["position"] = "custom"
        d.pop("position_desc", None)
        return await ask(update, ctx)
    d["position_desc"] = description
    for k in ("subject_ua", "subject_en"):
        d[k] = res[k].strip().rstrip(".")
        meta["auto"].add(k)
    for k in ("services_ua", "services_en"):
        d[k] = [s.strip().rstrip(";.") for s in res[k] if s.strip()]
        meta["auto"].add(k)
    d["_title"] = res.get("title", "")[:60]
    await ask(update, ctx)


async def on_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    d, meta = session(ctx)
    meta["actions"] += 1
    key = ctx.user_data.get("step")
    text = update.message.text
    if key is None and "doc_type" not in d:
        await update.message.reply_text("Натисни /new, щоб почати.")
        return
    if key is None:
        await update.message.reply_text("Скористайся кнопками під підсумком 👆 або /new.")
        return
    if key in TEXT_ONLY_BUTTONS:
        await update.message.reply_text("Обери варіант кнопкою вище 👆")
        return
    if key == "intake":
        return await do_intake(update, ctx, text[:4000])
    if key == "position_desc":
        return await do_position(update, ctx, text[:1500])
    value, err = validate(key, text, d)
    if err:
        await update.message.reply_text(f"❗ {err} Спробуй ще раз.")
        return
    apply_value(ctx, key, value)
    if key == "save_title":
        await update.message.reply_text(f"💾 Позицію «{value}» збережено.")
    await ask(update, ctx)


async def on_button(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if not allowed(update):
        return
    d, meta = session(ctx)
    meta["actions"] += 1
    data = q.data
    if data.startswith("set:"):
        _, key, value = data.split(":", 2)
        if ctx.user_data.get("step") != key:
            return  # стара кнопка
        if key == "name_en" and value == "__suggested__":
            value = tu.name_en_suggestion(d["name_ua"])
        if key == "address_en" and value == "__suggested__":
            value = d["_addr_sug"]
            meta["auto"].add("address_en")
        if key == "save_title" and value == "__title__":
            value = d["_title"]
        apply_value(ctx, key, value)
        if key == "address_en" and d.get("_addr_sug") == value:
            meta["auto"].add("address_en")
        label = display(key, d) if key != "save_title" else ("ні" if value == "-" else value)
        await q.edit_message_text(f"{STEP[key][1]}: {label}")
        await ask(update, ctx)
    elif data == "aiall":
        if ctx.user_data.get("step") != "date" or "intake" in d:
            return
        d["_want_ai"] = True
        await q.edit_message_reply_markup(None)
        await ask(update, ctx)
    elif data == "poshint":
        if ctx.user_data.get("step") != "position" or not d.get("_hint"):
            return
        d["position"] = "ai"
        await q.edit_message_text(f"Позиція: 🤖 за описом «{d['_hint']}»")
        await do_position(update, ctx, d["_hint"])
    elif data == "editmenu":
        await q.edit_message_reply_markup(edit_menu(d))
    elif data == "back":
        _, kb = summary(d, meta)
        await q.edit_message_reply_markup(kb)
    elif data.startswith("edit:"):
        key = data.split(":", 1)[1]
        meta["edits"] += 1
        d.pop(key, None)
        meta["auto"].discard(key)
        for k in CLEARS.get(key, []):
            d.pop(k, None)
        if key == "address_ua":
            d.pop("_addr_sug", None)
        d["_editing_any"] = True
        await q.edit_message_reply_markup(None)
        await ask(update, ctx)
    elif data == "restart":
        new_session(ctx)
        await q.edit_message_reply_markup(None)
        await ask(update, ctx)
    elif data == "gen":
        if next_missing(d):
            await ask(update, ctx)
            return
        await q.edit_message_reply_markup(None)
        with tempfile.TemporaryDirectory() as tmp:
            try:
                files = generate(d, tmp)
            except Exception:  # noqa: BLE001
                log.exception("Помилка генерації")
                await q.message.reply_text("😢 Помилка під час генерації. Перевір логи бота.")
                return
            for f in files:
                with open(f, "rb") as fh:
                    await q.message.reply_document(fh, filename=f.name)
        u = meta["usage"]
        secs = time.time() - meta["t0"]
        metrics.record({
            "user": metrics.user_hash(update.effective_user.id), "mode": d.get("intake", "manual"),
            "doc_type": d["doc_type"],
            "position_mode": ("ai" if is_ai_position(d) else "custom" if free_position(d)
                              else "preset" if needs_contract(d) else "-"),
            "seconds": round(secs), "user_actions": meta["actions"], "ai_calls": u.calls,
            "tokens_in": u.tokens_in, "tokens_out": u.tokens_out, "cost_usd": round(u.cost, 5),
            "ai_fields": len(meta["auto"]), "manual_edits": meta["edits"], "ai_errors": meta["ai_errors"],
            "docs": len(files),
        })
        await q.message.reply_text(
            f"Готово ✅  Час: {secs:.0f} с · дій: {meta['actions']} · AI-викликів: {u.calls} · "
            f"вартість: ${u.cost:.4f}\n/new — наступний кандидат.")
        ctx.user_data.clear()


def main():
    if not TOKEN:
        raise SystemExit("Вкажи BOT_TOKEN у файлі .env")
    if PUBLIC:
        log.warning("ALLOWED_USERS порожній — ПУБЛІЧНИЙ демо-режим (ліміт AI: %s/добу на користувача)",
                    AI_DAILY_LIMIT)
    log.info("AI: %s", f"{ai.PROVIDER}/{ai.MODEL}" if ai.enabled() else "вимкнено")
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler(["start", "new"], start))
    app.add_handler(CommandHandler("cancel", cancel))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("myid", myid))
    app.add_handler(CommandHandler("stats", stats))
    app.add_handler(CallbackQueryHandler(on_button))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    app.run_polling()


if __name__ == "__main__":
    main()
