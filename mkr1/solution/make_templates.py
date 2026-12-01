"""Створює ВИГАДАНІ двомовні шаблони NDA і Договору для публічної демо-версії.

Робочі шаблони компанії не публікуються (комерційна таємниця). Тут — вигадана компанія
ТОВ «Демо Хостинг», текст спрощений і не є юридичною консультацією.
Запуск: python make_templates.py  ->  templates/NDA_template.docx, templates/Contract_template.docx
"""
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

OUT = Path(__file__).parent / "templates"

COMPANY_UA = "Товариство з обмеженою відповідальністю «ДЕМО ХОСТИНГ»"
COMPANY_EN = "DEMO HOSTING Limited Liability Company"
COMPANY_SHORT_UA = "ТОВ «ДЕМО ХОСТИНГ»"
COMPANY_SHORT_EN = "DEMO HOSTING LLC"
DIRECTOR_UA = "директора Прикладенка Петра Петровича"
DIRECTOR_EN = "Director Petro Prykladenko"
REQ_UA = ("Код ЄДРПОУ: 00000000 (вигаданий)\nАдреса: Україна, 01001, м. Київ, вул. Прикладна, 1\n"
          "IBAN: UA00 0000 0000 0000 0000 0000 000")
REQ_EN = ("EDRPOU code: 00000000 (fictional)\nAddress: Ukraine, 01001, Kyiv, Prykladna St. 1\n"
          "IBAN: UA00 0000 0000 0000 0000 0000 000")


def base_doc():
    doc = Document()
    st = doc.styles["Normal"]
    st.font.name = "Times New Roman"
    st.font.size = Pt(10.5)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
    sec = doc.sections[0]
    sec.left_margin = sec.right_margin = Cm(1.8)
    sec.top_margin = sec.bottom_margin = Cm(1.6)
    hp = sec.header.paragraphs[0]
    hp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = hp.add_run("ДЕМО-ЗРАЗОК · вигадана компанія · не є юридичним документом  |  "
                   "DEMO SAMPLE · fictional company · not a legal document")
    r.font.size = Pt(8)
    r.font.color.rgb = RGBColor(0xC0, 0x39, 0x2B)
    return doc


def no_borders(table):
    tbl_pr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "nil")
        borders.append(el)
    tbl_pr.append(borders)


def cell_par(cell, text, bold=False, center=False, first=False, size=None):
    p = cell.paragraphs[0] if first else cell.add_paragraph()
    p.paragraph_format.space_after = Pt(3)
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER if center else WD_ALIGN_PARAGRAPH.JUSTIFY
    r = p.add_run(text)
    r.bold = bold
    if size:
        r.font.size = Pt(size)
    return p


def bilingual(doc, rows):
    """rows: список (ua, en, kind), kind: 'title' | 'head' | 'text' | 'list'."""
    t = doc.add_table(rows=1, cols=2)
    no_borders(t)
    for col in t.columns:
        col.width = Cm(8.7)
    ua, en = t.rows[0].cells
    for i, (tu, te, kind) in enumerate(rows):
        first = i == 0
        if kind == "title":
            cell_par(ua, tu, bold=True, center=True, first=first, size=12)
            cell_par(en, te, bold=True, center=True, first=first, size=12)
        elif kind == "head":
            cell_par(ua, tu, bold=True, first=first)
            cell_par(en, te, bold=True, first=first)
        else:
            cell_par(ua, tu, first=first)
            cell_par(en, te, first=first)
    return t


def signatures(doc):
    """Реквізити: ліва колонка — лише українською, права — лише англійською (як і весь договір)."""
    t = doc.add_table(rows=2, cols=2)
    no_borders(t)
    left = WD_ALIGN_PARAGRAPH.LEFT
    rows = [
        (["КОМПАНІЯ", COMPANY_SHORT_UA, *REQ_UA.split("\n"), "", "_______________ / П. П. Прикладенко /"],
         ["COMPANY", COMPANY_SHORT_EN, *REQ_EN.split("\n"), "", "_______________ / P. Prykladenko /"]),
        (["ВИКОНАВЕЦЬ", "{{NAME_UA}}", "РНОКПП: {{TAX_ID}}", "Адреса: {{ADDRESS_UA}}", "",
          "_______________ / {{SHORT_UA}} /"],
         ["CONTRACTOR", "{{NAME_EN}}", "Tax ID: {{TAX_ID}}", "Address: {{ADDRESS_EN}}", "",
          "_______________ / {{NAME_EN}} /"]),
    ]
    for r, (ua, en) in enumerate(rows):
        for cell, lines in zip(t.rows[r].cells, (ua, en)):
            for i, line in enumerate(lines):
                p = cell_par(cell, line, bold=(i == 0), first=(i == 0))
                p.alignment = left
            if r == 0:
                cell.add_paragraph()


PARTY_UA = (f"{COMPANY_UA} (далі — «Компанія»), в особі {DIRECTOR_UA}, що діє на підставі Статуту, з однієї "
            "сторони, та {{CITIZEN_UA}} України {{NAME_UA}}, РНОКПП {{TAX_ID}}, {{WHICH_UA}} проживає за "
            "адресою: {{ADDRESS_UA}} (далі — «{ROLE_UA}»), з іншої сторони, разом — «Сторони», уклали цей "
            "{DOC_UA} про таке:")
PARTY_EN = (f"{COMPANY_EN} (hereinafter — the “Company”), represented by {DIRECTOR_EN}, acting on the basis "
            "of the Charter, on the one hand, and {{NAME_EN}}, a citizen of Ukraine, Tax ID {{TAX_ID}}, "
            "residing at: {{ADDRESS_EN}} (hereinafter — the “{ROLE_EN}”), on the other hand, together — the "
            "“Parties”, have concluded this {DOC_EN} as follows:")


def party(role_ua, role_en, doc_ua, doc_en):
    return (PARTY_UA.replace("{ROLE_UA}", role_ua).replace("{DOC_UA}", doc_ua),
            PARTY_EN.replace("{ROLE_EN}", role_en).replace("{DOC_EN}", doc_en), "text")


def make_nda():
    doc = base_doc()
    bilingual(doc, [
        ("ДОГОВІР ПРО НЕРОЗГОЛОШЕННЯ КОНФІДЕНЦІЙНОЇ ІНФОРМАЦІЇ (NDA)",
         "NON-DISCLOSURE AGREEMENT (NDA)", "title"),
        ("м. Київ, {{DATE_UA}}", "Kyiv, {{DATE_EN}}", "text"),
        party("Отримувач", "Recipient", "Договір", "Agreement"),
        ("1. Конфіденційна інформація", "1. Confidential Information", "head"),
        ("1.1. Конфіденційною є будь-яка інформація, отримана Отримувачем від Компанії у зв'язку з "
         "співпрацею: дані клієнтів, вихідний код, інфраструктура серверів, фінансові показники, "
         "бізнес-плани, ціни, доступи та паролі.",
         "1.1. Confidential Information means any information received by the Recipient from the Company in "
         "connection with the cooperation: customer data, source code, server infrastructure, financial "
         "figures, business plans, prices, access credentials and passwords.", "text"),
        ("2. Обов'язки Отримувача", "2. Recipient’s Obligations", "head"),
        ("2.1. Не розголошувати Конфіденційну інформацію третім особам і використовувати її виключно для "
         "виконання завдань Компанії.",
         "2.1. Not to disclose Confidential Information to third parties and to use it solely to perform the "
         "Company’s tasks.", "text"),
        ("2.2. Не вводити Конфіденційну інформацію у публічні AI-сервіси без письмового дозволу Компанії.",
         "2.2. Not to enter Confidential Information into public AI services without the Company’s written "
         "permission.", "text"),
        ("2.3. Повернути або знищити всі матеріали на першу вимогу Компанії чи після припинення співпраці.",
         "2.3. To return or destroy all materials upon the Company’s first request or upon termination of "
         "cooperation.", "text"),
        ("3. Винятки", "3. Exceptions", "head"),
        ("3.1. Не є конфіденційною інформація, яка є загальнодоступною або має бути розкрита на вимогу "
         "закону.",
         "3.1. Information that is publicly available or must be disclosed as required by law is not "
         "confidential.", "text"),
        ("4. Строк дії", "4. Term", "head"),
        ("4.1. Договір набирає чинності з {{DATE_NUM}} і діє протягом співпраці та 3 (трьох) років після її "
         "припинення.",
         "4.1. This Agreement enters into force on {{DATE_NUM}} and remains valid during the cooperation and "
         "for 3 (three) years after its termination.", "text"),
        ("5. Прикінцеві положення", "5. Final Provisions", "head"),
        ("5.1. Договір складено українською та англійською мовами; у разі розбіжностей переважає українська "
         "версія.",
         "5.1. This Agreement is made in Ukrainian and English; in case of discrepancies the Ukrainian version "
         "prevails.", "text"),
    ])
    signatures(doc)
    doc.save(OUT / "NDA_template.docx")


def make_contract():
    doc = base_doc()
    bilingual(doc, [
        ("ДОГОВІР ПРО НАДАННЯ ПОСЛУГ № {{CONTRACT_NO}}", "SERVICE AGREEMENT No. {{CONTRACT_NO}}", "title"),
        ("м. Київ, {{DATE_UA}}", "Kyiv, {{DATE_EN}}", "text"),
        party("Виконавець", "Contractor", "Договір", "Agreement"),
        ("1. Предмет договору", "1. Subject of the Agreement", "head"),
        ("1.1. За цим Договором Виконавець зобов’язується надати Компанії послуги {{SUBJECT_UA}} "
         "(надалі – “Послуги”), а Компанія прийняти Послуги та виплатити винагороду за такі послуги "
         "відповідно до умов цього Договору.",
         "1.1. Under this Agreement, the Contractor undertakes to provide the Company with {{SUBJECT_EN}} "
         "services (the “Services”), and the Company undertakes to accept the Services and pay the "
         "remuneration for such Services in accordance with the terms of this Agreement.", "text"),
        ("Послуги включають:", "The Services include:", "text"),
        ("{{SERVICES_UA}}", "{{SERVICES_EN}}", "list"),
        ("2. Вартість і порядок оплати", "2. Price and Payment", "head"),
        ("2.1. Вартість послуг становить {{RATE_UA}} за одну годину.",
         "2.1. The price of services is {{RATE_EN}} per hour.", "text"),
        ("2.2. Оплата здійснюється щомісяця до 10 числа на підставі акта наданих послуг.",
         "2.2. Payment is made monthly by the 10th day on the basis of the act of services rendered.", "text"),
        ("3. Конфіденційність", "3. Confidentiality", "head"),
        ("3.1. Сторони дотримуються умов Договору про нерозголошення від {{DATE_NUM}}.",
         "3.1. The Parties comply with the Non-Disclosure Agreement dated {{DATE_NUM}}.", "text"),
        ("4. Строк дії", "4. Term", "head"),
        ("4.1. Договір діє з {{DATE_NUM}} до 31 грудня наступного року і може бути розірваний будь-якою "
         "Стороною з повідомленням за 14 днів.",
         "4.1. This Agreement is valid from {{DATE_NUM}} until 31 December of the following year and may be "
         "terminated by either Party with 14 days’ notice.", "text"),
        ("5. Прикінцеві положення", "5. Final Provisions", "head"),
        ("5.1. Договір складено українською та англійською мовами; у разі розбіжностей переважає українська "
         "версія.",
         "5.1. This Agreement is made in Ukrainian and English; in case of discrepancies the Ukrainian version "
         "prevails.", "text"),
    ])
    signatures(doc)
    doc.save(OUT / "Contract_template.docx")


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    make_nda()
    make_contract()
    print("OK:", *OUT.glob("*.docx"))
