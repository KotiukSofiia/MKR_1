"""Юніт-тести детермінованих «інструментів».  python tests/test_core.py"""
import os
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("BOT_TOKEN", "test")
import bot  # noqa: E402
import text_utils as tu  # noqa: E402

# ІПН
assert tu.ipn_check("3775423429") and not tu.ipn_check("3775423428")
assert tu.ipn_gender("3775423429") == "f" and tu.ipn_gender("3470023413") == "m"
assert tu.ipn_birthdate("3775423429") == date(2003, 5, 14)
for b, m in [(date(1990, 1, 1), True), (date(2004, 12, 31), False)]:
    i = tu.make_ipn(b, m)
    assert tu.ipn_check(i) and tu.ipn_birthdate(i) == b and tu.ipn_gender(i) == ("m" if m else "f")
# стать з по батькові
assert tu.gender_from_patronymic("Ткачук Оксана Ігорівна") == "f"
assert tu.gender_from_patronymic("Гнатюк Богдан Петрович") == "m"
assert tu.gender_from_patronymic("Сміт Джон") is None
# транслітерація КМУ №55
assert tu.name_en_suggestion("Згурський Юрій Олексійович") == "Yurii Zghurskyi"
assert tu.name_en_suggestion("Яковенко Євгенія Іванівна") == "Yevheniia Yakovenko"
# суми прописом
assert tu.money_ua(3, 0) == "3,00 долари США (три долари США 00 центів)"
assert tu.money_en(21, 50) == "USD 21.50 (twenty-one US dollars and 50 cents)"
# валідація
assert bot.validate("tax_id", "377 542 3429", {}) == ("3775423429", None)
assert bot.validate("tax_id", "3775423428", {})[1]
assert bot.validate("name_ua", "ткачук оксана ігорівна", {}) == ("Ткачук Оксана Ігорівна", None)
assert bot.validate("name_ua", "Oksana Tkachuk", {})[1]
assert bot.validate("rate", "4,5", {}) == ("4.50", None)
assert bot.validate("date", "31.02.2026", {})[1]
print("OK: усі юніт-тести пройдено")
