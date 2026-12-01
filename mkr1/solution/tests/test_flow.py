"""Тест повного сценарію діалогу з підміненим LLM (без мережі і без Telegram).
    python tests/test_flow.py
"""
import asyncio, sys, os, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["ANTHROPIC_API_KEY"] = "test"; os.environ["BOT_TOKEN"] = "test"
os.environ["DATA_DIR"] = tempfile.mkdtemp()
import bot, ai
from types import SimpleNamespace as NS
# fake LLM
def fake_extract(text,today):
    return ({"name_ua":"литвиненко дарина олегівна","name_en":"Daryna Lytvynenko","address_ua":"Україна, 79005, Львівська обл., м. Львів, вул. Князя Романа, 18, кв. 4",
     "address_en":"Ukraine, 79005, Lviv Oblast, Lviv, Kniazia Romana St. 18, apt. 4","tax_id":"3775423428","date":"01.12.2026",
     "contract_no":"24/11","rate":6.5,"position_hint":"UI/UX дизайн панелі","notes":None}, ai.Usage(1,900,200,1.2,[{"tool":"x"}]))
def fake_pos(desc):
    return ({"title":"UI/UX Designer","subject_ua":"з UI/UX дизайну","subject_en":"UI/UX design","services_ua":["a","b","c"],"services_en":["a","b","c"]}, ai.Usage(1,500,300,2,[{"tool":"p"}]))
fake_extract.__name__="extract_candidate"; fake_pos.__name__="generate_position"
ai.extract_candidate=fake_extract; ai.generate_position=fake_pos
log=[]
class Msg:
    chat_id=1
    text=""
    async def reply_html(self,t,reply_markup=None): log.append(("BOT",t,[[b.text for b in r] for r in reply_markup.inline_keyboard] if reply_markup else None))
    async def reply_text(self,t,reply_markup=None): log.append(("BOT",t,None))
    async def reply_document(self,fh,filename): log.append(("DOC",filename,None))
class Q:
    def __init__(s,data): s.data=data; s.message=Msg()
    async def answer(s): pass
    async def edit_message_text(s,t): log.append(("EDIT",t,None))
    async def edit_message_reply_markup(s,m): pass
class Bot:
    async def send_chat_action(s,*a): pass
ctx=NS(user_data={},bot_data={},bot=Bot())
user=NS(id=42)
def upd_text(t):
    m=Msg(); m.text=t; return NS(message=m,effective_message=m,effective_user=user,callback_query=None)
def upd_btn(d):
    q=Q(d); return NS(callback_query=q,effective_message=q.message,effective_user=user,message=None)
async def main():
    m=Msg(); u=NS(message=m,effective_message=m,effective_user=user)
    await bot.start(u,ctx)
    await bot.on_button(upd_btn("set:doc_type:both"),ctx)
    await bot.on_button(upd_btn("aiall"),ctx)
    await bot.on_text(upd_text("Я Литвиненко Дарина Олегівна (Daryna Lytvynenko), Львів, вул. Князя Романа 18, кв. 4, 79005. ІПН 3775423428, договір 24/11 від 01.12.2026, ставка 6.5$"),ctx)
    # ipn wrong -> asked
    await bot.on_text(upd_text("3775423429"),ctx)
    await bot.on_button(upd_btn("poshint"),ctx)
    await bot.on_button(upd_btn("edit:rate"),ctx)
    await bot.on_text(upd_text("7"),ctx)
    await bot.on_button(upd_btn("gen"),ctx)
asyncio.run(main())
for l in log: print(l[0], l[1][:200].replace("\n"," | "), l[2] or "")
docs = [l[1] for l in log if l[0] == "DOC"]
assert docs == ["NDA_DEMO_DarynaLytvynenko.docx", "Contract_DEMO_DarynaLytvynenko.docx"], docs
assert any("Контрольна цифра" in l[1] for l in log), "ІПН з опискою мав бути відхилений"
import metrics; rows = metrics.load(); assert rows[-1]["mode"] == "ai" and rows[-1]["manual_edits"] == "1"
print("\nOK: сценарій пройдено")
