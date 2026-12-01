"""Заповнення .docx-шаблонів: заміна {{ПОЛІВ}} зі збереженням форматування."""
import copy
import re
from docx import Document

PLACEHOLDER = re.compile(r"\{\{[A-Z0-9_]+\}\}")


def iter_paragraphs(doc):
    """Усі абзаци документа: тіло, таблиці (вкладені теж), колонтитули."""
    def from_container(container):
        for p in container.paragraphs:
            yield p
        for t in getattr(container, "tables", []):
            for row in t.rows:
                seen = set()
                for cell in row.cells:
                    if id(cell._tc) in seen:  # об'єднані клітинки
                        continue
                    seen.add(id(cell._tc))
                    yield from from_container(cell)
    yield from from_container(doc)
    for s in doc.sections:
        for part in (s.header, s.footer, s.first_page_header, s.first_page_footer):
            yield from from_container(part)


def replace_in_paragraph(p, old, new):
    """Замінює текст навіть якщо Word розбив його на кілька runs.
    Нове значення отримує форматування першого run-у збігу."""
    count = 0
    while True:
        runs = p.runs
        full = "".join(r.text for r in runs)
        idx = full.find(old)
        if idx < 0:
            return count
        pos = 0
        start_run = end_run = None
        for i, r in enumerate(runs):
            nxt = pos + len(r.text)
            if start_run is None and idx < nxt:
                start_run, start_off = i, idx - pos
            if start_run is not None and idx + len(old) <= nxt:
                end_run, end_off = i, idx + len(old) - pos
                break
            pos = nxt
        if start_run == end_run:
            r = runs[start_run]
            r.text = r.text[:start_off] + new + r.text[end_off:]
        else:
            first, last = runs[start_run], runs[end_run]
            first.text = first.text[:start_off] + new
            for r in runs[start_run + 1:end_run]:
                r.text = ""
            last.text = last.text[end_off:]
        count += 1


def expand_list(doc, key, items):
    """Абзац, що містить лише {{KEY}}, розмножується — по одному на кожен пункт."""
    for p in list(iter_paragraphs(doc)):
        if p.text.strip() == key:
            for item in items:
                new_p = copy.deepcopy(p._p)
                p._p.addprevious(new_p)
            # заповнюємо створені копії
            prev = p._p.getprevious()
            copies = []
            for _ in items:
                copies.append(prev)
                prev = prev.getprevious()
            copies.reverse()
            from docx.text.paragraph import Paragraph
            for el, item in zip(copies, items):
                replace_in_paragraph(Paragraph(el, p._parent), key, item)
            p._p.getparent().remove(p._p)


def fill(template_path, out_path, values, lists=None):
    doc = Document(template_path)
    for key, items in (lists or {}).items():
        expand_list(doc, "{{%s}}" % key, items)
    for p in iter_paragraphs(doc):
        if "{{" not in p.text:
            continue
        for key, val in values.items():
            replace_in_paragraph(p, "{{%s}}" % key, str(val))
    leftovers = {m for p in iter_paragraphs(doc) for m in PLACEHOLDER.findall(p.text)}
    doc.save(out_path)
    return leftovers
