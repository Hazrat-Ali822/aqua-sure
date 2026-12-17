"""Builds AQUA_SURE_Demo_Guide.pdf: a picture-led guide to show and explain the whole system.

The text is Roman Urdu; every menu, button and field name stays in English because that is what
is printed on the screen. The screenshots come from the test site (aquasure.pythonanywhere.com)
as it stood on 14 December 2026 and are kept in demo_screens/. Run demo_shots.py to see how they
are cropped and numbered. Re-run this script after changing the text.
"""

import os
import re
from xml.sax.saxutils import escape

from aqua_pdf import (
    BODY,
    GREY,
    INK,
    NAVY,
    RULE,
    TEAL,
    TEXT_W,
    ZEBRA,
    SpecDocument,
)
from demo_shots import BADGE as BADGE_RGB
from demo_shots import prepare
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import (
    CondPageBreak,
    Flowable,
    Image,
    KeepTogether,
    PageBreak,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "AQUA_SURE_Demo_Guide.pdf")

ORANGE = colors.Color(BADGE_RGB[0] / 255, BADGE_RGB[1] / 255, BADGE_RGB[2] / 255)
ICE = colors.HexColor("#EAF8FC")
AQUA = colors.HexColor("#0796C7")
SAND = colors.HexColor("#FFF6E0")
SAND_LINE = colors.HexColor("#E0A526")
ROSE = colors.HexColor("#FDECEC")
ROSE_LINE = colors.HexColor("#C0392B")

TXT = ParagraphStyle("txt", parent=BODY, fontSize=10.5, leading=15, spaceAfter=7)
CELLTXT = ParagraphStyle("celltxt", parent=BODY, fontSize=9.6, leading=13, spaceAfter=0)
FIELD = ParagraphStyle("field", parent=CELLTXT, fontName="Arial-Bold", textColor=NAVY)
NUM = ParagraphStyle(
    "num", parent=CELLTXT, fontName="Arial-Bold", textColor=colors.white, alignment=1, fontSize=10.5
)
BUL = ParagraphStyle("bul", parent=TXT, leftIndent=12, bulletIndent=2, spaceAfter=4, fontSize=10.2, leading=14.5)
CAP = ParagraphStyle("cap", parent=BODY, fontSize=8.4, leading=11, textColor=GREY, alignment=1, spaceAfter=0)
TAG = ParagraphStyle("tag", fontName="Arial-Bold", fontSize=11, leading=14, textColor=colors.white, alignment=1)
STEP_TITLE = ParagraphStyle("steptitle", fontName="Arial-Bold", fontSize=19, leading=23, textColor=NAVY)
PATH = ParagraphStyle("path", parent=CELLTXT, fontSize=9.8, textColor=NAVY)
BOXHEAD = ParagraphStyle("boxhead", parent=CELLTXT, fontName="Arial-Bold", fontSize=9.6, spaceAfter=2)
BOXTXT = ParagraphStyle("boxtxt", parent=CELLTXT, fontSize=9.8, leading=13.6)
H1 = ParagraphStyle("h1", fontName="Arial-Bold", fontSize=19, leading=23, textColor=NAVY, spaceBefore=4, spaceAfter=9)
H2 = ParagraphStyle("h2", fontName="Arial-Bold", fontSize=13, leading=17, textColor=TEAL, spaceBefore=6, spaceAfter=5)

d = SpecDocument(OUT, "AQUA SURE Demo Guide", "Demo and training guide")
S = d.story


def mark(text):
    """Escapes text and turns [[name]] into bold, so screen names stand out."""
    return re.sub(r"\[\[(.+?)\]\]", r"<b>\1</b>", escape(text))


def P(text, style=TXT):
    return Paragraph(mark(text), style)


def h1(text):
    S.extend([PageBreak(), Paragraph(escape(text), H1)])


def h2(text):
    S.extend([CondPageBreak(90), Paragraph(escape(text), H2)])


def para(text):
    S.append(P(text))


def bullets(items):
    for item in items:
        S.append(Paragraph(mark(item), BUL, bulletText="•"))


def shot(name, width, caption=None):
    path, w, h = prepare(name)
    image = Image(path, width=width, height=width * h / w)
    rows = [[image]]
    if caption:
        rows.append([Paragraph(mark(caption), CAP)])
    table = Table(rows, colWidths=[width + 8], hAlign="CENTER")
    table.setStyle(TableStyle([
        ("BOX", (0, 0), (0, 0), 0.8, RULE),
        ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ("TOPPADDING", (0, 0), (0, 0), 3),
        ("BOTTOMPADDING", (0, 0), (0, 0), 3),
        ("TOPPADDING", (0, 1), (0, 1), 3),
        ("BOTTOMPADDING", (0, 1), (0, 1), 0),
    ]))
    return table


def numbered(rows):
    """Rows of (number, screen name, what to do). The number matches the badge on the picture."""
    data = [[Paragraph(str(n), NUM), P(field, FIELD), P(text, CELLTXT)] for n, field, text in rows]
    table = Table(data, colWidths=[24, 128, TEXT_W - 152])
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), ORANGE),
        ("ROWBACKGROUNDS", (1, 0), (-1, -1), [colors.white, ZEBRA]),
        ("LINEBELOW", (0, 0), (-1, -1), 0.5, RULE),
        ("BOX", (0, 0), (-1, -1), 0.5, RULE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (1, 0), (-1, -1), 7),
    ]))
    return table


def box(kind, title, lines):
    """A coloured note: 'say' (what to tell the audience), 'warn' (take care) or 'eg' (real example)."""
    fill, line = {"say": (ICE, AQUA), "warn": (ROSE, ROSE_LINE), "eg": (SAND, SAND_LINE)}[kind]
    cells = [Paragraph(escape(title), BOXHEAD)] + [P(t, BOXTXT) for t in lines]
    table = Table([[cells]], colWidths=[TEXT_W])
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), fill),
        ("LINEBEFORE", (0, 0), (0, -1), 3.5, line),
        ("LEFTPADDING", (0, 0), (-1, -1), 11),
        ("RIGHTPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    return table


def say(lines):
    return box("say", "Bol kar samjhayein", lines)


def warn(lines):
    return box("warn", "Dhyan dein", lines)


def example(lines):
    return box("eg", "Asli example (test site ki entry)", lines)


def step_header(tag, title, path):
    left = Paragraph(tag, TAG)
    table = Table(
        [[left, Paragraph(escape(title), STEP_TITLE)], [P("[[Menu:]] " + path, PATH), ""]],
        colWidths=[66, TEXT_W - 66],
    )
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, 0), TEAL),
        ("BACKGROUND", (0, 1), (-1, 1), ICE),
        ("SPAN", (0, 1), (1, 1)),
        ("VALIGN", (0, 0), (-1, 0), "MIDDLE"),
        ("TOPPADDING", (0, 0), (0, 0), 9),
        ("BOTTOMPADDING", (0, 0), (0, 0), 9),
        ("LEFTPADDING", (1, 0), (1, 0), 12),
        ("TOPPADDING", (0, 1), (-1, 1), 6),
        ("BOTTOMPADDING", (0, 1), (-1, 1), 7),
        ("LEFTPADDING", (0, 1), (-1, 1), 10),
        ("LINEBELOW", (1, 0), (1, 0), 0.8, RULE),
    ]))
    return table


def page(*flowables, header=None):
    """Starts a new page with an optional step header and gives every flowable a little air."""
    S.append(PageBreak())
    if header:
        S.extend([header, Spacer(1, 9)])
    for i, item in enumerate(flowables):
        if i:
            S.append(Spacer(1, 8))
        S.append(item)


class Flow(Flowable):
    """The business in eight boxes: what happens, in the order it happens."""

    BOXES = [
        ("Maal kharidna", "Buying > Order material"),
        ("Maal aaya", "Buying > Order material > Receive"),
        ("Supplier ko paisa", "Buying > Pay supplier"),
        ("Bottle banana", "Making > Make bottles"),
        ("Bottle bechna", "Selling > Bills and orders > Sales"),
        ("Paisa lena", "Selling > Customer accounts > Money received"),
        ("Kharcha likhna", "Expenses and salary > Expenses"),
        ("Profit dekhna", "Home aur Profit and production"),
    ]

    def __init__(self):
        super().__init__()
        self.gap = 22
        self.bw = (TEXT_W - 3 * self.gap) / 4
        self.bh = 82
        self.rowgap = 30
        self.width = TEXT_W
        self.height = 2 * self.bh + self.rowgap

    def wrap(self, aw, ah):
        return self.width, self.height

    def draw(self):
        c = self.canv
        title = ParagraphStyle("ft", parent=CELLTXT, fontName="Arial-Bold", fontSize=10.5, leading=13, textColor=NAVY)
        menu = ParagraphStyle("fm", parent=CELLTXT, fontSize=8.3, leading=10.4, textColor=GREY)
        for i, (name, where) in enumerate(self.BOXES):
            row, col = divmod(i, 4)
            x = col * (self.bw + self.gap)
            y = self.height - self.bh - row * (self.bh + self.rowgap)
            c.setFillColor(ICE)
            c.setStrokeColor(AQUA)
            c.setLineWidth(1.2)
            c.roundRect(x, y, self.bw, self.bh, 8, stroke=1, fill=1)
            c.setFillColor(ORANGE)
            c.circle(x + 15, y + self.bh - 15, 9.5, stroke=0, fill=1)
            c.setFillColor(colors.white)
            c.setFont("Arial-Bold", 10.5)
            c.drawCentredString(x + 15, y + self.bh - 18.6, str(i + 1))
            p = Paragraph(escape(name), title)
            w, h = p.wrap(self.bw - 36, 40)
            p.drawOn(c, x + 31, y + self.bh - 11 - h)
            q = Paragraph(escape(where), menu)
            w, h = q.wrap(self.bw - 16, 40)
            q.drawOn(c, x + 8, y + 8)
            c.setStrokeColor(AQUA)
            c.setFillColor(AQUA)
            if col < 3:
                ax = x + self.bw + 3
                ay = y + self.bh / 2
                c.line(ax, ay, ax + self.gap - 8, ay)
                path = c.beginPath()
                path.moveTo(ax + self.gap - 4, ay)
                path.lineTo(ax + self.gap - 11, ay + 4)
                path.lineTo(ax + self.gap - 11, ay - 4)
                path.close()
                c.drawPath(path, stroke=0, fill=1)
        c.setStrokeColor(AQUA)
        c.setLineWidth(1.2)
        c.setDash(3, 3)
        mid = self.height - self.bh - self.rowgap / 2
        c.line(self.bw / 2, self.height - self.bh - 3, self.bw / 2, mid)
        c.line(self.bw / 2, mid, TEXT_W - self.bw / 2, mid)
        c.line(TEXT_W - self.bw / 2, mid, TEXT_W - self.bw / 2, self.height - self.bh - self.rowgap + 1)
        c.setDash()


def table(headers, rows, widths):
    head = ParagraphStyle("th", parent=CELLTXT, fontName="Arial-Bold", textColor=colors.white)
    data = [[Paragraph(escape(h), head) for h in headers]]
    data += [[P(c, CELLTXT) for c in row] for row in rows]
    t = Table(data, colWidths=[w * TEXT_W for w in widths], repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, ZEBRA]),
        ("BOX", (0, 0), (-1, -1), 0.5, RULE),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, RULE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 4.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
    ]))
    return t


# ---------------------------------------------------------------------------------- title page
d.title_page(
    "Demo Guide",
    "Poora system A se Z tak: kaise chalta hai aur kaise entry karni hai",
    [
        ("Document", "Demo aur training guide"),
        ("Version", "1.0 | 14 December 2026"),
        ("Site", "Test site (PythonAnywhere)"),
        ("Zaban", "Roman Urdu; screen ke naam English me"),
        ("Demo ka waqt", "Takreeban 45 se 60 minute"),
    ],
    "Step 1 se Step 9 ke examples test site par ki gayi asli entries hain (1 se 14 December 2026). Section 4 "
    "(Demo ka tarteeb) ke \"Badlav\" wale numbers hisaab lagakar likhe gaye hain, abhi chala kar nahi dekhe; "
    "demo me unhe check karte chalein. Is me koi password nahi hai; apne username aur password se sign in "
    "karein. Screen ke naam English me isliye hain ke screen par wahi likha milta hai.",
)

# ---------------------------------------------------------------------------------- 1. overview
S.append(Paragraph("1. Yeh system kya karta hai", H1))
para(
    "AQUA SURE aap ke pani ke business ka register hai, lekin screen par. Aap maal kharidne se le kar bottle "
    "bechne aur paisa wasool karne tak har kaam ki ek entry karte hain. Baqi sab hisaab (stock, customer ka "
    "baqaya, cash, bank aur profit) system khud update kar deta hai."
)
h2("Poora kaam ek nazar me")
S.extend([Flow(), Spacer(1, 6)])
S.append(P(
    "Har dabbe me upar Roman Urdu me kaam likha hai aur neeche menu ka English naam (screen par wahi likha hota "
    "hai). Is guide ke Step 1 se Step 8 isi tarteeb me hain.",
    CAP,
))
h2("Teen baatein jo hamesha yaad rakhein")
bullets([
    "[[Ek kaam, ek entry.]] Wohi baat do jagah likhne ki zaroorat nahi.",
    "[[Stock, paisa aur profit khud badalte hain.]] Unhe haath se badalne ki zaroorat nahi.",
    "[[Save ya Approve ke baad entry badli nahi jati.]] Is liye Save se pehle ek baar parh lein. Ghalti ho to "
    "naya record bana kar theek karte hain (jaise sale ke liye Return goods, Step 7).",
])
h2("Kaun sa kaam kis ka hai")
S.append(table(
    ["Role", "Kya karta hai"],
    [
        ["Owner", "Sab kuch dekhta hai, orders aur kharche Approve karta hai."],
        ["Purchasing, Storekeeper", "Order dena, maal receive karna, stock sambhalna."],
        ["Production Supervisor", "Bottle ka plan banana aur Mark bottles made."],
        ["Sales Officer, Salesman", "Sale karna, paisa lena, bottle wapis lena."],
        ["Accountant, Auditor", "Hisaab check karna: Ledger check, Trial balance, Profit and loss."],
    ],
    [0.32, 0.68],
))
S.append(Spacer(1, 4))
S.append(P(
    "Har user ka ek role hota hai. Jis kaam ki ijazat role ko na ho, uske liye \"Permission denied\" ka page aata "
    "hai; yeh system ka apna bandobast hai, koi kharabi nahi.",
    CAP,
))

# ---------------------------------------------------------------------------------- 2. reading the screen
h1("2. Screen ko kaise parhein")
S.append(Spacer(1, 2))
S.append(shot("home", 350, "Home page. Number wale nishan neeche ki list se milate hain. (Waiting to send ke saamne laal 3 sirf test browser ki purani entries hain; aap ki screen par nahi hoga.)"))
S.append(Spacer(1, 8))
S.append(numbered([
    (1, "Menu (left side)", "Yahan se saare kaam kholte hain: Buying, Making, Stock, Selling, Delivery, Expenses "
        "and salary, Setup. Group par click karein to uske kaam khul jate hain. Phone par menu upar ke Menu "
        "button se khulta hai."),
    (2, "Waiting to send", "Agar internet na ho ya server jawab na de, to entry yahan mehfooz ho jati hai aur "
        "baad me khud chali jati hai."),
    (3, "Quick actions", "Roz ke 6 bade buttons: Receive stock, Plan bottles to make, New sale, Money received, "
        "New expense, Salesman loads. Dabate hi seedha form khulta hai."),
    (4, "Today", "Aaj ka kaam: maal aaya, bottle bane, sale hui, paisa mila. \"Nothing yet\" ka matlab abhi koi "
        "entry nahi."),
    (5, "This month", "Is mahine ka hisaab. Neeche paisa baqi (Money to collect), Profit this month aur Stock "
        "in godown bhi nazar aate hain."),
]))
S.append(Spacer(1, 8))
S.append(box("say", "Form bharne ke 3 usool", [
    "1. Jis naam ke saath * (star) ho, woh zaroor bharein.",
    "2. Save ek hi baar dabayein aur 5 se 15 second intezar karein.",
    "3. Date wahi rehne dein jo aaj ki dikhai deti hai (purani date ki entry na karni ho to).",
]))

# ---------------------------------------------------------------------------------- 3. set-up
h1("3. Pehle se tayyar setup (dobara na banayein)")
para(
    "Kaam shuru karne se pehle yeh cheezein ek baar bani hui hain. Roz ke kaam me inhe sirf chunna hota hai, "
    "dobara likhna nahi."
)
S.append(table(
    ["Cheez", "Menu", "Jo bana hua hai"],
    [
        ["Product", "Setup > Products", "Aqua Sure Drinking Water 19 L (AQ-19L): 19 litre ki wapis hone wali "
            "bottle. Kam az kam stock: 100."],
        ["Prices", "Setup > Prices", "AQ-19L: Retail 180, Wholesale 150, Distributor 130 (PKR, 1 Dec 2026 se)."],
        ["Raw materials", "Setup > Raw materials", "19 L bottle cap (RM-CAP19), Tamper-proof neck seal (RM-SEAL), "
            "19 L bottle label (RM-LABEL), Mineral additive blend (RM-MINERAL)."],
        ["Suppliers", "Setup > Suppliers", "SUP-001 Chenab Packaging Works (15 din ka udhaar), SUP-002 Al-Noor "
            "Minerals and Chemicals (30 din)."],
        ["Godowns", "Setup > Godowns", "Main Godown - Plant (MAIN) aur Damaged and Rejected Stock."],
        ["Recipe", "Making > What goes in a bottle", "AQ19-STD v2: 100 bottle banane ke liye kitna maal lagta hai (approved)."],
        ["Customers", "Setup > Customers", "5 customers, neeche screen me."],
    ],
    [0.17, 0.25, 0.58],
))
S.append(Spacer(1, 8))
S.append(shot("customers", 215, "Setup > Customers. 1 = naya customer, 2 = Credit limit (kitna udhaar de sakte hain)."))
S.append(Spacer(1, 8))
S.append(box("say", "Credit limit aur price kaise lagti hain", [
    "Credit limit = customer kitna udhaar le sakta hai. Limit 0 ka matlab sirf cash. Limit se zyada udhaar par "
    "system sale rok deti hai (Step 5 me dekhein).",
    "Price system khud lagata hai. Har customer ke record me ek Price list hoti hai (Retail, Wholesale ya "
    "Distributor): Retail 180, Wholesale 150, Distributor 130. Abhi Khan Family, Noor Dental Clinic aur Walk-in "
    "Retail par hain, Bismillah Wholesale par, Rizwan Distributor par.",
]))

# ---------------------------------------------------------------------------------- Step 1
page(
    shot("po_new", 322, "New order to supplier. Number wale nishan neeche ki list se milate hain."),
    numbered([
        (1, "Supplier *", "Maal dene wala. Chunein: Chenab Packaging Works (SUP-001)."),
        (2, "Deliver to godown *", "Maal kis godown me aayega. Chunein: Main Godown - Plant (MAIN)."),
        (3, "Order date *", "Aaj ki date rehne dein."),
        (4, "Material *", "Kya mangwana hai. Chunein: 19 L bottle cap (RM-CAP19)."),
        (5, "Quantity *", "Kitna. Likhein: 3000"),
        (6, "Price per unit (PKR) *", "Ek piece ki qeemat. Likhein: 6.50"),
    ]),
    P(
        "[[Discount]] aur [[Tax]] me 0 rehne dein. Doosra maal (seal, label) Item 2 aur Item 3 me isi tarah bharein; "
        "zyada ho to [[Add another item]] dabayein. Phir [[Place order]] dabayein."
    ),
    header=step_header("STEP 1", "Supplier ko order dena", "Buying > Order material > New order to supplier"),
)
page(
    shot("po_detail", 322, "Order ka page: Save ke baad yeh khulta hai."),
    numbered([
        (1, "Status", "Order ki haalat. Partially received = kuch maal aa chuka, kuch baqi hai."),
        (2, "Receive stock", "Maal aane par yeh button dabayein (Step 2). Yeh sirf approved order par nazar aata hai."),
        (3, "Approved by", "Kis ne, kab manzoor kiya."),
    ]),
    P(
        "[[Place order:]] naye order par Owner [[Place order]] dabata hai: save aur approve ek sath. Staff sirf "
        "Save karta hai (draft), phir Owner [[Approve]] karta hai. Approve ke baad order badla nahi ja sakta aur "
        "list me us par [[Receive]] ka button aa jata hai."
    ),
    example([
        "PO-000001 (1 Dec 2026), Chenab Packaging Works: 3,000 caps x 6.50 + 3,000 seals x 2.20 + 3,000 labels "
        "x 3.00 = PKR 35,100.",
    ]),
    say([
        "Pehle hum supplier ko order dete hain. Abhi na maal aaya, na paisa gaya; sirf order likha gaya hai.",
    ]),
    header=step_header("STEP 1", "Order Approve karna", "Buying > Order material > (order kholein) > Approve"),
)

# ---------------------------------------------------------------------------------- Step 2
page(
    shot("receive", 322, "Receive stock. Order ke page se Receive stock dabane par yeh form khulta hai."),
    numbered([
        (1, "Godown *", "Maal kis godown me rakha: Main Godown - Plant (MAIN)."),
        (2, "Date received *", "Jis din maal aaya (aaj ki date)."),
        (3, "good quantity", "Jitna theek maal mila. Yeh stock me chala jata hai (\"Goes into stock\")."),
        (4, "rejected quantity", "Jitna kharab ya wapis hone wala maal. Yeh stock me nahi jata aur order par baqi "
            "rehta hai."),
        (5, "Receive stock", "Sab check karke dabayein."),
    ]),
    P("Quantity pehle se likhi hoti hai; kam ya kharab ho to badlein. [[Notes]]: delivery note number."),
    example([
        "GRN-000001 (2 Dec): 2,950 caps theek + 50 kharab; 3,000 seals; 2,900 labels. Stock me sirf theek maal "
        "gaya: PKR 34,475 ka.",
    ]),
    say([
        "Supplier ko 3,000 caps bhejne the. 2,950 theek nikle, 50 kharab wapis. Sirf 2,950 stock me gaye aur "
        "supplier ko bhi sirf 2,950 ke paise dene hain.",
    ]),
    header=step_header("STEP 2", "Maal receive karna", "Buying > Order material > Receive"),
)
page(
    shot("grn_detail", 322, "Material that arrived (GRN) ka page: receive hone ke baad."),
    numbered([
        (1, "Order to supplier", "Yeh maal kis order ka hai (link par click karke order dekh sakte hain)."),
        (2, "Received on", "Kis tareekh ko aaya."),
        (3, "Stock movement", "Stock ka aana jana (SM-000019). Link se dekh sakte hain."),
    ]),
    P(
        "Receive hote hi teen cheezein khud hoti hain: (1) stock barhta hai, (2) supplier ka udhaar barhta hai "
        "([[Reports > Money we owe]]), (3) order ki baqi quantity ([[Outstanding]]) kam ho jati hai."
    ),
    example([
        "GRN-000003 (13 Dec): Chenab ki delivery note DN-7743, 100 labels baqi maal aaya x PKR 3.00 = PKR 300.",
    ]),
    P("[[Kahan dekhein:]] Buying > History (saare orders), Stock > Stock in godown, Reports > Money we owe."),
    header=step_header("STEP 2", "Maal aa gaya: natija", "Buying > History > (order kholein) > GRN"),
)

# ---------------------------------------------------------------------------------- Step 3
page(
    shot("pay_supplier", 296, "Pay supplier. Page ke upar likha hai: zyada dene par advance ban jata hai."),
    numbered([
        (1, "Supplier *", "Jise paisa dena hai: Chenab Packaging Works."),
        (2, "Payment date *", "Aaj ki date."),
        (3, "Amount (PKR) *", "Kitna diya. Likhein: 20000"),
        (4, "Paid from *", "Paisa kahan se gaya: 1100 Cash in hand ya 1110 Bank."),
        (5, "Cheque or transaction ID", "Bank transfer ya cheque ka number (jaise TRF-10231)."),
        (6, "Save payment", "Dabayein."),
    ]),
    example([
        "SP-000001 (3 Dec): Chenab Packaging Works ko PKR 20,000, 1110 Bank se, TRF-10231.",
        "SP-000002 (13 Dec): Al-Noor Minerals and Chemicals ko PKR 22,500, Bank se, CHQ-3004.",
    ]),
    say([
        "Maal ka paisa hum baad me bhi de sakte hain. Jab dete hain to yahan likhte hain aur supplier ka udhaar "
        "kam ho jata hai. Zyada de dein to supplier ke paas hamara advance ban jata hai.",
    ]),
    P("[[Kahan dekhein:]] Buying > Pay supplier (list), Reports > Money we owe."),
    header=step_header("STEP 3", "Supplier ko paisa dena", "Buying > Pay supplier > New payment to supplier"),
)

# ---------------------------------------------------------------------------------- Step 4
page(
    shot("recipes", 300, "Making > What goes in a bottle."),
    numbered([
        (1, "New recipe", "Naya recipe banane ke liye (roz ke kaam me zaroorat nahi)."),
        (2, "Status", "Approved recipe badla nahi jata; badlav ke liye naya version (v1, v2) banate hain."),
        (3, "Effective from / to", "Recipe kis tareekh se kis tareekh tak chalta hai (v2 10 Dec se; v1 9 Dec tak)."),
    ]),
    say([
        "Recipe ek nuskha hai: 100 bottle banane ke liye kitne caps, seals, labels aur mineral lagte hain. "
        "Bottle ka plan banate waqt system isi nuskhe se maal hisaab karta hai.",
    ]),
    header=step_header("STEP 4", "Recipe (nuskha): pehle se bana hua", "Making > What goes in a bottle"),
)
page(
    shot("batch_new", 282, "Plan bottles to make."),
    numbered([
        (1, "What you can make now", "Screen batati hai ke maal se abhi kitni bottle ban sakti hain (2028) aur "
            "kaun sa maal sab se pehle khatam hoga (19 L bottle cap)."),
        (2, "Product *", "Kya banana hai: Aqua Sure Drinking Water 19 L (AQ-19L)."),
        (3, "Godown *", "Maal is godown se liya jayega aur bani hui bottle isi me jayegi."),
        (4, "Date *", "Aaj ki date."),
        (5, "Bottles to make *", "Plan kitni bottle ka hai. Likhein: 400"),
        (6, "Supervisor", "Zaroori nahi. Naam chun sakte hain."),
    ]),
    P("Sab bhar kar [[Save]] dabayein."),
    warn([
        "Recipe (nuskha) us tareekh ke hisaab se chalta hai (\"The recipe in use on this date decides how much "
        "material each bottle needs\"). Agar maal kam ho to screen [[Plan anyway]] ka tick deti hai; tick karne par "
        "plan phir bhi save ho jata hai.",
    ]),
    say([
        "Plan likhne se stock me koi farq nahi parta. Maal tab nikalta hai jab hum bottle bani hui likhte hain.",
    ]),
    header=step_header("STEP 4", "Bottle banane ka plan", "Making > Make bottles > Plan bottles to make"),
)
page(
    P("Bottle ban jane ke baad batch kholein aur [[Mark bottles made]] dabayein. Is form me yeh naam hote hain:"),
    table(
        ["Screen ka naam", "Kya likhein"],
        [
            ["Bottles made", "Kitni bottle bhari gayi (achhi + kharab). Page par likha hai: All bottles filled, good and bad."],
            ["Good bottles (go to inventory)", "Achhi bottle. Khali chhodein to saari bani hui bottle achhi ginti hai. Save karte hi yeh khud Inventory me aa jati hain; haath se add nahi karni."],
            ["Bad bottles (kept out of inventory)", "Kharab bottle. Khali chhodein to koi kharab nahi. Inventory me nahi jati."],
            ["Why fewer?", "Sirf tab jab plan se kam bani ho."],
            ["Materials actually used", "Har maal ka Used. Screen Should use khud bhar deti hai; farq ho to badlein."],
            ["Mark bottles made", "Sab check karke yeh button dabayein."],
        ],
        [0.38, 0.62],
    ),
    say([
        "Bottle banate hi caps, seals aur labels stock se kam ho jate hain aur sirf achhi bottle stock me aati hain.",
    ]),
    header=step_header("STEP 4", "Bottle bani likhna: Mark bottles made", "Making > Make bottles > (batch kholein) > Mark bottles made"),
)
page(
    shot("batch_detail", 300, "PB-000003 jab Mark bottles made ho chuka."),
    numbered([
        (1, "Should make", "Plan kitni bottle ka tha: 400."),
        (2, "Made", "Asal me kitni bottle bhari gayi (achhi aur kharab milakar): 392."),
        (3, "Why fewer?", "Plan se kam bani to wajah: Power cut."),
        (4, "Good", "Achhi bottle. Yeh stock me gayi: 388."),
        (5, "Bad", "Kharab bottle. Yeh stock se bahar rahi: 4."),
        (6, "Cost per good bottle", "Maal ka kharcha achhi bottles par baant diya: PKR 14.26."),
    ]),
    example(["PB-000003 (10 Dec): 400 plan, 392 bani, 388 achhi, 4 kharab, wajah Power cut. Maal ka kharcha PKR "
             "5,533.20."]),
    say(["Bottle banate hi caps, seals aur labels stock se kam ho gaye aur taiyar bottle stock me aa gayi. Kharab "
         "bottle stock me nahi gayi."]),
    header=step_header("STEP 4", "Bottle ban gayi: natija", "Making > Make bottles > (batch kholein)"),
)

# ---------------------------------------------------------------------------------- Step 5
page(
    numbered([
        (1, "Customer *", "Kis ko becha. Walk-in pehle se chuna hota hai."),
        (2, "Customer name, Phone number", "Sirf jab walk-in 19 L bottle saath le jaye aur khali wapis na de."),
        (3, "Product, Quantity", "Kya becha aur kitni bottle."),
        (4, "Empties returned: 19 L bottle", "Customer ne khali bottle wapis di to kitni (nahi di to khali)."),
        (5, "Payment", "Paid in full, On credit (udhaar), ya Paid a part. Paid a part par amount likhein."),
        (6, "Paid by *", "Cash ya Bank."),
        (7, "More", "Godown, sale date, cheque number aur notes. Aam sale me kholne ki zaroorat nahi."),
    ]),
    P("Price khud lag jati hai (customer ki Price list ke hisaab se). Phir [[Save]] dabayein."),
    box("eg", "Asli examples", [
        "Cash: Khan Family - House 21, 5 x 180 = PKR 900, Paid in full, Cash (SI-000007).",
        "Udhaar: Noor Dental Clinic, 20 x 180 = PKR 3,600, On credit (SI-000008).",
        "Distributor: Rizwan Water Distribution, 150 x 130 = PKR 19,500; Paid a part, 10,000 Bank se; 100 khali bottle wapis "
        "(SI-000006).",
    ]),
    header=step_header("STEP 5", "Bottle bechna (Sale)", "Selling > Bills and orders > Sales > New sale"),
)
page(
    shot("sale_detail", 322, "SI-000006: sale ka page."),
    numbered([
        (1, "Print bill", "Customer ke liye chhapa hua bill."),
        (2, "Money received", "Baqaya ka paisa lene ka button (Step 6)."),
        (3, "Return goods", "Bottle wapis aaye to (Step 7)."),
        (4, "Balance due", "Customer ne abhi kitna dena hai: PKR 5,500."),
        (5, "Due date", "Is tareekh tak paisa dena hai (customer ki udhaar muddat)."),
    ]),
    say([
        "Sale likhte hi stock se bottle kam ho gayi. Jitna paisa mila woh cash ya bank me gaya, baqi customer ke "
        "naam par udhaar likha gaya. Khali bottle ka hisaab alag rehta hai (Empty bottles > Pending bottles).",
    ]),
    warn([
        "Credit limit: Khan Family ka limit 0 hai. 5 bottle (PKR 900) bina paisa liye bechne par screen likhti hai: "
        "\"Credit limit exceeded ... Collect at least PKR 900.00 now\". Yani kam az kam 900 abhi lein. Yeh kharabi "
        "nahi, system ka bachao hai.",
        "Stock check: stock se zyada bottle likhein to \"Not enough ... available ... needed\" ka message aata hai "
        "aur sale save nahi hoti.",
    ]),
    header=step_header("STEP 5", "Sale ho gayi: natija", "Selling > Bills and orders > Sales > (sale kholein)"),
)

# ---------------------------------------------------------------------------------- Step 6
page(
    shot("money_choose", 300, "Pehle customer chunein, phir Continue."),
    numbered([
        (1, "Customer *", "Jis ne paisa diya. (Sale ke page ke Money received button se customer pehle se chuna hota hai.)"),
        (2, "Continue", "Dabayein. Agle page par us customer ke khule bills nazar aate hain."),
    ]),
    P("Paisa lene ke do raste hain: (1) sale ke page par [[Money received]] button; (2) menu se "
      "[[Selling > Customer accounts > Money received > New money received]], customer chun kar [[Continue]]."),
    say([
        "Customer paisa de to hum pehle yeh dekhte hain ke kis customer ne diya, phir uske khule bills samne aa "
        "jate hain.",
    ]),
    header=step_header("STEP 6", "Paisa wasool karna: customer chunein", "Selling > Customer accounts > Money received > New money received"),
)
page(
    shot("money_form", 300, "Money received: customer ke khule bills ke saath."),
    numbered([
        (1, "Payment date *", "Jis din paisa mila."),
        (2, "Amount (PKR) *", "Kitna mila. Likhein: 12000"),
        (3, "Paid by *", "Cash ya Bank."),
        (4, "Put towards open bills", "Jis bill par paisa lagana hai uske saamne rakam likhein. Khali chhorein to skip."),
        (5, "Save money received", "Dabayein."),
    ]),
    example([
        "RCT-000008 (13 Dec): Rizwan Water Distribution se PKR 12,000; SI-000004 par 8,000 aur SI-000006 par 4,000.",
    ]),
    P("Page par likha hai: \"Leave a bill empty to skip it. Anything not applied stays as customer credit.\""),
    header=step_header("STEP 6", "Paisa wasool karna: form", "Selling > Customer accounts > Money received > New money received > Continue"),
)
page(
    shot("receipt_detail", 322, "RCT-000009 jab paisa bills par lag chuka."),
    numbered([
        (1, "Amount", "Customer ne kitna diya: PKR 2,000."),
        (2, "Unapplied", "Jo paisa abhi kisi bill par nahi laga. Ab 0.00 hai."),
        (3, "Applied to", "Kin bills par laga: SI-000005 par 720 aur SI-000008 par 1,280."),
    ]),
    P(
        "Agar kisi bill ka naam na likha ho to paisa [[customer credit]] ban jata hai aur receipt par \"Partly "
        "unapplied\" likha aata hai. Uske page par [[Apply to invoices]] dabayein aur bill chun kar [[Apply]] karein."
    ),
    example([
        "RCT-000009 (13 Dec): Noor Dental Clinic ne counter par 2,000 diye, bill ka naam nahi; baad me Apply.",
    ]),
    say([
        "Customer paisa de to yahan likhte hain. Customer ka baqaya usi waqt kam ho jata hai aur paisa cash ya bank "
        "me nazar aata hai.",
    ]),
    header=step_header("STEP 6", "Paisa lag gaya: natija", "Selling > Customer accounts > Money received > (receipt kholein)"),
)

# ---------------------------------------------------------------------------------- Step 7
page(
    shot("return_form", 322, "Return goods."),
    numbered([
        (1, "Return date *", "Jis din bottle wapis aayi."),
        (2, "Reason *", "Wajah, chhota sa likhein (jaise: leak ya galat order)."),
        (3, "Good stock goes to *", "Theek bottle kahan jayegi: Main Godown - Plant (MAIN)."),
        (4, "Damaged stock goes to", "Kharab bottle kahan jayegi: Damaged and Rejected Stock."),
        (5, "Good", "Kitni bottle theek wapis aayi."),
        (6, "Damaged", "Kitni kharab wapis aayi."),
        (7, "Save return", "Dabayein."),
    ]),
    P("Sale ke page par [[Return goods]] button se yeh form khulta hai. Returns ki list me sirf dekha ja sakta hai "
      "(\"To return goods, open the sale they were sold on\")."),
    header=step_header("STEP 7", "Bottle wapis (Return)", "Selling > Bills and orders > Sales > (sale kholein) > Return goods"),
)
page(
    shot("returns_list", 330, "Selling > Bills and orders > Returns: SR-000001."),
    P(
        "Wapis aayi bottles ki qeemat customer ke account me [[credit]] ban jati hai. Page par likha hai: "
        "\"Returned goods come back at the cost they left at. The credit is applied to this invoice first, "
        "then to the customer's oldest unpaid bills; the rest stays as customer credit.\""
    ),
    example([
        "SR-000001 (9 Dec): Bismillah General Store, sale SI-000001. 1 theek aur 1 kharab bottle wapis, credit "
        "2 x 150 = PKR 300. Theek bottle Main Godown me gayi, kharab Damaged and Rejected Stock me.",
        "Customer balances me Bismillah ka Credit PKR 300 nazar aata hai; woh agli sale par khud lag jayega.",
    ]),
    say([
        "Customer ne bottle wapis ki to uska paisa hum ne rakh liya nahi, uske khate me jama likh diya. Agli "
        "khareed par woh kam ho jayega.",
    ]),
    header=step_header("STEP 7", "Return ke baad kya hota hai", "Selling > Bills and orders > Returns"),
)

# ---------------------------------------------------------------------------------- Step 8
page(
    shot("expense_new", 275, "Record expense."),
    numbered([
        (1, "Type of expense *", "Kharche ki qism: Electricity bill, Fuel and tolls, ..."),
        (2, "Date *", "Kharche ki tareekh."),
        (3, "What it was for *", "Kis cheez ka kharcha. Jaise: November electricity bill for the plant."),
        (4, "Amount (PKR) *", "Kitna. Likhein: 18500"),
        (5, "How it was paid *", "Paid now = abhi diya. Paid later = baad me dena hai."),
        (6, "Paid from (cash or bank)", "Sirf Paid now par nazar aata hai: cash ya bank. (Salesman load sirf route ke cash ke kharche par.)"),
        (7, "Bill or receipt number", "Bill ka number (agar hai)."),
        (8, "Save", "Dabayein."),
    ]),
    warn([
        "Page ke upar likha hai: \"The expense posts nothing until it is approved. Approved expenses cannot be "
        "edited.\" Yani Save se hisaab me nahi chadhta; Approve ke baad chadhta hai aur phir badla nahi jata.",
    ]),
    header=step_header("STEP 8", "Kharcha likhna", "Expenses and salary > Expenses > New expense"),
)
page(
    shot("expense_detail", 322, "EXP-000002: kharcha jo baad me diya gaya."),
    numbered([
        (1, "Status", "Approved, paid = manzoor ho gaya aur paisa de diya gaya."),
        (2, "Payment", "Paid later = pehle likha, paisa baad me diya."),
        (3, "Journal entry", "Hisaab ki entry jo Approve par khud bani (JE-000029)."),
        (4, "Payment journal", "Paisa dene ki entry jo Pay par khud bani (JE-000030)."),
    ]),
    P(
        "[[Paid now:]] Save, phir Approve. Bas.  [[Paid later:]] Save, Approve (kharcha likha gaya, paisa baqi), "
        "jab paisa dein to [[Pay]] dabayein, Paid from (cash account) aur Payment date check karke [[Save payment]] "
        "dabayein. Approve se pehle ghalti ho to [[Edit]] ya [[Cancel expense]] ho sakta hai."
    ),
    example([
        "EXP-000001 (10 Dec): Electricity bill PKR 18,500, Bank se, Approve.",
        "EXP-000002 (14 Dec): Fuel and tolls PKR 9,600, Al-Madina Fuel Station, Paid later, bill FC-2026-118; "
        "Approve; phir Pay (1100 Cash in hand).",
    ]),
    say([
        "Kharcha likha to profit kam ho gaya. Agar abhi paisa nahi diya (Paid later) to woh \"dena baqi\" me nazar "
        "aata hai jab tak Pay na karein.",
    ]),
    header=step_header("STEP 8", "Kharcha approve aur pay", "Expenses and salary > Expenses > (kharcha kholein)"),
)

# ---------------------------------------------------------------------------------- Step 9
page(
    shot("stock", 300, "Stock > Stock in godown."),
    numbered([
        (1, "Godown", "Kisi ek godown ka stock dekhne ke liye."),
        (2, "Stock level", "Below minimum chunein to sirf kam stock wali cheezein aati hain."),
        (3, "Total value", "Dikhaye gaye stock ki kul qeemat (PKR 53,562.10)."),
        (4, "On hand", "Kitna maujood hai. Main godown me bottle: 586."),
        (5, "Average cost", "Ek piece ki ausat qeemat."),
    ]),
    example([
        "Main godown me 586 bottle, 2,049 caps, 2,099 seals, 2,099 labels, 48 kg mineral. Damaged and Rejected "
        "Stock me 1 bottle.",
    ]),
    header=step_header("STEP 9", "Check karein: stock", "Stock > Stock in godown"),
)
page(
    shot("balances", 300, "Selling > Customer accounts > Customer balances."),
    numbered([
        (1, "Credit limit", "Kitna udhaar de sakte hain."),
        (2, "Open invoices", "Customer ke baqi bills."),
        (3, "Credit", "Customer ke jama paise (jaise return ka credit)."),
    ]),
    example([
        "Money to collect (Home par) PKR 7,520 = Noor Dental Clinic 2,320 + Rizwan Water Distribution 5,500 - "
        "Bismillah General Store ka credit 300.",
    ]),
    say([
        "Yahan har customer ka hisaab ek nazar me hai: kitna udhaar, kitni limit, kitna paisa jama.",
    ]),
    header=step_header("STEP 9", "Check karein: customers", "Selling > Customer accounts > Customer balances"),
)
page(
    shot("profit", 300, "Profit and production (December 2026)."),
    numbered([
        (1, "Month", "Konsa mahina dekhna hai."),
        (2, "Money from sales", "Sale ka paisa: PKR 39,820."),
        (3, "Cost of bottles sold", "Jo bottle bechi unka kharcha: PKR 3,712.90."),
        (4, "Other costs", "Bijli, fuel wagaira: PKR 28,100."),
        (5, "Profit", "Sale - bottle ka kharcha - baqi kharche = PKR 8,007.10."),
    ]),
    say([
        "Profit yahan khud nikalta hai: sale ke paise me se bottle ka kharcha aur baqi kharche kam kar ke.",
    ]),
    header=step_header("STEP 9", "Check karein: profit", "Profit and production"),
)
page(
    shot("ledger", 300, "For accountant > Ledger check."),
    numbered([
        (1, "Result", "All accounts reconcile = sab hisaab aapas me mil rahe hain. Koi farq aaye to accountant ko batayein."),
    ]),
    P("[[Reports]] me yeh hain: Sales and profit, Money to collect, Money we owe, Salesman cash check, Stock in "
      "vehicles, Bottles made, Stock history, Expenses by type, Staff cost. Har report CSV file ki tarah "
      "spreadsheet me download ho sakti hai."),
    shot("reports", 250, "Reports."),
    header=step_header("STEP 9", "Ledger check aur Reports", "For accountant > Ledger check  |  Reports"),
)

# ---------------------------------------------------------------------------------- demo order
h1("4. Demo ka tarteeb (45 minute)")
para(
    "Yeh numbers 14 Dec 2026 ke hain aur hisaab lagakar likhe gaye hain (abhi chala kar nahi dekhe). Agar test "
    "site par koi aur entry ho gayi ho to \"Pehle\" ke numbers alag honge, lekin \"Badlav\" wahi rahega. Shuru karne se pehle yeh 4 numbers note kar lein: Money we owe 14,775 "
    "(Reports), Money to collect 7,520 (Home), Bottle in Main godown 586 (Stock in godown), Profit this month "
    "8,007.10 (Home)."
)
S.append(table(
    ["#", "Kya karein", "Kya likhein", "Badlav (hisaab se)"],
    [
        ["1", "Home dikhayein", "Quick actions aur Today samjhayein.", "Koi badlav nahi."],
        ["2", "Step 1: order", "Chenab Packaging Works, 19 L bottle cap, 1000 x 6.50 = 6,500. Place order.",
            "Stock me farq nahi."],
        ["3", "Step 2: maal receive", "Order material me Receive: good 1000 (pehle se likha), rejected 0.",
            "Caps 2,049 se 3,049. Money we owe 14,775 se 21,275."],
        ["4", "Step 3: supplier ko paisa", "Chenab, 5,000, Paid from 1110 Bank.", "Money we owe 21,275 se 16,275."],
        ["5", "Step 4: bottle banana", "Plan 100 bottle. Phir Mark bottles made: Made 100, Good 98, Bad 2.",
            "Main godown me bottle 586 se 684."],
        ["6", "Step 5: credit limit", "New sale: Khan Family - House 21, 5 bottle, Payment On credit; "
            "Save (rukegi). Phir Paid in full, Cash.", "Pehle message, phir sale. Bottle 684 se 679."],
        ["7", "Step 5: udhaar sale", "Rizwan Water Distribution, 20 bottle, kuch paisa nahi (20 x 130 = 2,600).",
            "Rizwan ka baqaya 5,500 se 8,100. Money to collect 7,520 se 10,120. Bottle 679 se 659."],
        ["8", "Step 6: paisa wasool", "Money received: Rizwan se 3,000 Cash; Put towards open bills me SI-000006 "
            "ke saamne 3,000.", "Rizwan ka Open invoices 8,100 se 5,100. Money to collect 10,120 se 7,120."],
        ["9", "Step 8: kharcha", "New expense: Fuel and tolls, 1,500, Paid now, 1100 Cash in hand; Approve.",
            "Is kharche se Profit this month 1,500 kam (sales se bhi badalta hai, neeche note dekhein)."],
        ["10", "Step 9: check", "Stock in godown, Customer balances, Profit and production, Ledger check.",
            "All accounts reconcile."],
    ],
    [0.05, 0.2, 0.43, 0.32],
))
S.append(Spacer(1, 6))
S.append(P(
    "Note: Profit this month sales se bhi badalta hai (rows 6 aur 7), is liye shuru ke 8,007.10 se seedha "
    "mawazna na karein; kharche se sirf 1,500 ka farq aata hai.",
    CAP,
))
S.append(Spacer(1, 8))
S.append(box("say", "Demo ka sab se accha andaz", [
    "Har step par pehle bolein ke kaun sa kaam hai, phir form par numbers dikhayein, phir Save, aur aakhir me "
    "natija (Home ya list me nayi entry aur badla hua number).",
    "Sab se zyada asar: Khan Family ki sale ka rukna (credit limit) aur 20 bottle ki sale ke baad Money to collect "
    "ka khud badalna.",
]))

# ---------------------------------------------------------------------------------- tips
h1("5. Demo wale din ke liye batein")
h2("Chalte waqt")
bullets([
    "Demo se pehle sign in kar lein aur ek baar Home khol lein.",
    "Free hosting par har Save 5 se 15 second le sakta hai. 5 second baad screen par \"The server is slow to "
    "answer. Waiting a little longer...\" aa sakta hai. Yeh normal hai, intezar karein.",
    "Save par sirf ek baar click karein aur Save ke dauran page chhor kar na jayein.",
    "Naye customer ya maal banane ke bajay pehle se bane hue use karein (Setup wala hissa).",
    "Date aaj ki rehne dein.",
])
h2("Agar yeh nazar aaye")
S.append(table(
    ["Screen par", "Matlab", "Kya karein"],
    [
        ["The server is slow to answer...", "Server dheema hai, entry ja rahi hai.", "Intezar karein, dobara click na karein."],
        ["Saved on this device. There is no connection...", "Internet ya server nahi mila; entry mehfooz hai.",
            "Menu me Waiting to send kholein; internet aane par khud chali jati hai, ya Send now dabayein."],
        ["Credit limit exceeded ...", "Customer ka udhaar limit se zyada ho jata.", "Itna paisa abhi lein jitna likha hai, ya owner se poochein."],
        ["Not enough ... in ...", "Stock kam hai.", "Kam bottle likhein ya pehle Step 4 se bottle banayein."],
        ["Permission denied", "Is user ke role ko is kaam ki ijazat nahi.", "Sahi role wale user se karwayein."],
    ],
    [0.3, 0.3, 0.4],
))
h2("Aam sawal")
S.append(table(
    ["Sawal", "Jawab"],
    [
        ["Ghalti ho gayi to?", "Save ya Approve ke baad entry badli nahi jati. Sale ki ghalti Return goods se theek "
            "hoti hai; kharcha Approve se pehle Edit ya Cancel expense se; baqi ke liye accountant se poochein."],
        ["Paisa kahan dikhta hai?", "Home par Money to collect aur Profit this month; Reports me poori tafseel."],
        ["Kya internet ke baghair chalega?", "Entry Waiting to send me mehfooz ho jati hai aur internet aane par "
            "khud chali jati hai."],
    ],
    [0.3, 0.7],
))

# ---------------------------------------------------------------------------------- glossary
h1("6. Lafz aur numbers ka matlab")
S.append(table(
    ["Likha hota hai", "Matlab", "Example"],
    [
        ["PO", "Order to supplier", "PO-000001"],
        ["GRN", "Material that arrived (maal aane ki entry)", "GRN-000001"],
        ["SP", "Payment to supplier", "SP-000001"],
        ["PB", "Make bottles (bottle banane ka batch)", "PB-000001"],
        ["SI", "Sale (bill)", "SI-000001"],
        ["RCT", "Money received", "RCT-000001"],
        ["SR", "Return (bottle wapis)", "SR-000001"],
        ["EXP", "Expense (kharcha)", "EXP-000001"],
        ["JE", "Journal entry: hisaab ki entry jo system khud banata hai", "JE-000029"],
        ["SM", "Stock movement: stock ka aana jana", "SM-000019"],
        ["C-, SUP-, RM-, AQ-", "Customer, supplier, raw material aur product ka code", "C-004, SUP-001, RM-CAP19, AQ-19L"],
    ],
    [0.22, 0.5, 0.28],
))
S.append(Spacer(1, 8))
S.append(table(
    ["Lafz", "Matlab"],
    [
        ["Godown", "Store room jahan maal ya bottle rakhi jati hain."],
        ["Draft, Approve", "Draft = abhi likha hai, manzoor nahi hua. Approve = manzoori."],
        ["Balance due, baqaya", "Jo paisa abhi dena baqi hai."],
        ["Credit", "Jama paisa jo customer ka hai (jaise return ka credit)."],
        ["Posted", "Hisaab me chadh gaya. Is ke baad entry badli nahi jati."],
        ["Rejected, Bad", "Kharab maal ya bottle jo stock me nahi gina jata."],
    ],
    [0.3, 0.7],
))

# ---------------------------------------------------------------------------------- more modules
h1("7. Aur bhi hai (is guide me nahi)")
para(
    "Neeche ke kaam system me maujood hain lekin is guide me unki step-by-step entry shamil nahi, kyunke unhe "
    "test site par abhi nahi chalaya gaya. Inke liye alag guide baad me banega."
)
S.append(table(
    ["Menu", "Kya karta hai"],
    [
        ["Selling > Bills and orders > Customer orders", "Customer ka order pehle likhna, baad me sale banana."],
        ["Delivery > Salesman loads, Deliveries, Salesman shortages", "Salesman ko gaari me bottle dena, route par "
            "deliveries, shaam ko hisaab aur kami (shortage)."],
        ["Making > Water tests", "Pani ki jaanch ki hadein, jo Mark bottles made me bhari jati hain."],
        ["Stock > Adjust stock", "Maal ki ginti me farq theek karna. Bottle yahan se add nahi hoti; Inventory me sirf toot-phoot ya gum bottle kam (Remove bottles) ho sakti hai."],
        ["Expenses and salary > Salaries, Salary setup, Advances, Commission", "Tankhwah, advance aur commission."],
        ["For accountant", "Journal entries, Chart of accounts, Month closing, Trial balance, Profit and loss, "
            "Balance sheet, Ledger check, Activity log."],
        ["Setup > Users", "Naye users banana, unke roles dena, password set karna aur sign-in band karna."],
        ["Website messages", "Website se aaye hue sawal."],
    ],
    [0.4, 0.6],
))

d.build()
print(OUT)
