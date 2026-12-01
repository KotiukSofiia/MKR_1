"""Транслітерація, дати, суми прописом (UA/EN)."""
import re
from datetime import date

# ---------- Транслітерація (офіційна, Постанова КМУ №55 від 27.01.2010)
_TR = {
    "а": "a", "б": "b", "в": "v", "г": "h", "ґ": "g", "д": "d", "е": "e", "є": "ie",
    "ж": "zh", "з": "z", "и": "y", "і": "i", "ї": "i", "й": "i", "к": "k", "л": "l",
    "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "kh", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "shch", "ь": "", "ю": "iu",
    "я": "ia", "'": "", "’": "", "ʼ": "", "`": "",
}
_TR_START = {"є": "ye", "ї": "yi", "й": "y", "ю": "yu", "я": "ya"}


def translit_word(word):
    out, low = [], word.lower()
    for i, ch in enumerate(low):
        if ch == "г" and i > 0 and low[i - 1] == "з":
            res = "gh"
        elif i == 0 and ch in _TR_START:
            res = _TR_START[ch]
        else:
            res = _TR.get(ch, ch)
        out.append(res)
    s = "".join(out)
    return s[:1].upper() + s[1:]


def translit(text):
    return "-".join(" ".join(translit_word(w) for w in part.split()) for part in text.split("-"))


def split_name(name_ua):
    """'Прізвище Ім'я По батькові' -> (прізвище, ім'я, по батькові)."""
    parts = name_ua.split()
    return parts[0], (parts[1] if len(parts) > 1 else ""), " ".join(parts[2:])


def name_en_suggestion(name_ua):
    surname, first, _ = split_name(name_ua)
    return f"{translit(first)} {translit(surname)}".strip()


def short_name_ua(name_ua):
    surname, first, patr = split_name(name_ua)
    initials = " ".join(f"{w[0]}." for w in (first, patr) if w)
    return f"{surname} {initials}".strip()


def file_slug(name_en):
    return re.sub(r"[^A-Za-z0-9]", "", name_en.title()) or "Candidate"


# ---------- Дати
MONTHS_UA = ["січня", "лютого", "березня", "квітня", "травня", "червня", "липня",
             "серпня", "вересня", "жовтня", "листопада", "грудня"]
MONTHS_EN = ["January", "February", "March", "April", "May", "June", "July",
             "August", "September", "October", "November", "December"]


def parse_date(s):
    m = re.fullmatch(r"\s*(\d{1,2})[./-](\d{1,2})[./-](\d{4})\s*", s)
    if not m:
        return None
    try:
        return date(int(m[3]), int(m[2]), int(m[1]))
    except ValueError:
        return None


def date_num(d):
    return d.strftime("%d.%m.%Y")


def date_ua(d):
    return f"{d.day} {MONTHS_UA[d.month - 1]} {d.year}"


def date_en(d):
    return f"{d.day} {MONTHS_EN[d.month - 1]} {d.year}"


# ---------- Числа прописом
_UA_ONES_M = ["", "один", "два", "три", "чотири", "п'ять", "шість", "сім", "вісім", "дев'ять"]
_UA_ONES_F = ["", "одна", "дві", "три", "чотири", "п'ять", "шість", "сім", "вісім", "дев'ять"]
_UA_TEENS = ["десять", "одинадцять", "дванадцять", "тринадцять", "чотирнадцять", "п'ятнадцять",
             "шістнадцять", "сімнадцять", "вісімнадцять", "дев'ятнадцять"]
_UA_TENS = ["", "", "двадцять", "тридцять", "сорок", "п'ятдесят", "шістдесят", "сімдесят",
            "вісімдесят", "дев'яносто"]
_UA_HUND = ["", "сто", "двісті", "триста", "чотириста", "п'ятсот", "шістсот", "сімсот",
            "вісімсот", "дев'ятсот"]


def plural_ua(n, one, few, many):
    n = abs(n) % 100
    if 11 <= n <= 14:
        return many
    return {1: one, 2: few, 3: few, 4: few}.get(n % 10, many)


def _ua_triplet(n, fem=False):
    ones = _UA_ONES_F if fem else _UA_ONES_M
    words = [_UA_HUND[n // 100]]
    t = n % 100
    if 10 <= t < 20:
        words.append(_UA_TEENS[t - 10])
    else:
        words += [_UA_TENS[t // 10], ones[t % 10]]
    return [w for w in words if w]


def int_to_words_ua(n):
    if n == 0:
        return "нуль"
    words = []
    th, rest = divmod(n, 1000)
    if th:
        words += _ua_triplet(th, fem=True) + [plural_ua(th, "тисяча", "тисячі", "тисяч")]
    words += _ua_triplet(rest)
    return " ".join(words)


_EN_ONES = ["", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
            "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen",
            "eighteen", "nineteen"]
_EN_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


def _en_under_1000(n):
    words = []
    if n >= 100:
        words += [_EN_ONES[n // 100], "hundred"]
        n %= 100
    if n >= 20:
        words.append(_EN_TENS[n // 10] + ("-" + _EN_ONES[n % 10] if n % 10 else ""))
    elif n:
        words.append(_EN_ONES[n])
    return words


def int_to_words_en(n):
    if n == 0:
        return "zero"
    th, rest = divmod(n, 1000)
    words = (_en_under_1000(th) + ["thousand"]) if th else []
    return " ".join(words + _en_under_1000(rest))


def parse_money(s):
    s = s.strip().replace(" ", "").replace("$", "").replace(",", ".")
    if not re.fullmatch(r"\d{1,6}(\.\d{1,2})?", s):
        return None
    dollars, _, cents = s.partition(".")
    return int(dollars), int((cents + "00")[:2])


def money_ua(dollars, cents):
    """3,00 долари США (три долари США 00 центів)"""
    d_word = plural_ua(dollars, "долар", "долари", "доларів")
    c_word = plural_ua(cents, "цент", "центи", "центів")
    return (f"{dollars:,}".replace(",", " ") + f",{cents:02d} {d_word} США "
            f"({int_to_words_ua(dollars)} {d_word} США {cents:02d} {c_word})")


def money_en(dollars, cents):
    """USD 3.00 (three US dollars and 00 cents)"""
    d_word = "dollar" if dollars == 1 else "dollars"
    c_word = "cent" if cents == 1 else "cents"
    return f"USD {dollars:,}.{cents:02d} ({int_to_words_en(dollars)} US {d_word} and {cents:02d} {c_word})"


# ---------- Пункти послуг
def clean_services(text):
    """Кожен рядок -> окремий пункт; прибирає маркери, ставить ; та . в кінці."""
    items = [re.sub(r"^\s*[-–—•*·\d.)]+\s*", "", line).strip() for line in text.splitlines()]
    items = [i.rstrip(";.,") for i in items if i]
    return [i + (";" if n < len(items) - 1 else ".") for n, i in enumerate(items)]


# ---------- РНОКПП (ІПН): контрольна сума, дата народження, стать
_IPN_W = [-1, 5, 7, 9, 4, 6, 10, 5, 7]


def ipn_check(ipn):
    """True, якщо 10-значний ІПН має правильну контрольну цифру."""
    if not (isinstance(ipn, str) and ipn.isdigit() and len(ipn) == 10):
        return False
    s = sum(int(c) * w for c, w in zip(ipn[:9], _IPN_W))
    return (s % 11) % 10 == int(ipn[9])


def ipn_gender(ipn):
    """9-та цифра: непарна — чоловік ('m'), парна — жінка ('f')."""
    return "m" if int(ipn[8]) % 2 else "f"


def ipn_birthdate(ipn):
    """Перші 5 цифр — кількість днів від 31.12.1899."""
    from datetime import timedelta
    return date(1899, 12, 31) + timedelta(days=int(ipn[:5]))


def gender_from_patronymic(name_ua):
    """'...івна/ївна/инична' -> 'f', '...ович/йович/ич' -> 'm', інакше None."""
    _, _, patr = split_name(name_ua)
    p = patr.lower()
    if p.endswith(("івна", "ївна", "вна", "инична")):
        return "f"
    if p.endswith(("ович", "евич", "йович", "ич")):
        return "m"
    return None


def make_ipn(birth, male, serial=1234):
    """Генерує ВИГАДАНИЙ ІПН з правильною контрольною сумою (для тестів/демо)."""
    from datetime import date as _d
    days = (birth - _d(1899, 12, 31)).days
    s = f"{days:05d}{serial % 1000:03d}"
    gdig = 1 if male else 2
    body = s + str(gdig)
    ctrl = (sum(int(c) * w for c, w in zip(body, _IPN_W)) % 11) % 10
    return body + str(ctrl)
