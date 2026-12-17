"""Builds AQUA_SURE_One_Page_Map.pdf: one A4 page that says which job is done from which menu.

Roman Urdu text; every menu, button and field name stays in English because that is what is
printed on the screen. The menu names come from templates/app/shell.html, the button names from
the views (add_label, submit_label, Action) and from the test-site run kept in the demo guide.
Re-run this script after changing the text.
"""

import os
import re
from xml.sax.saxutils import escape

from aqua_pdf import BODY, GREY, INK, NAVY, PAGE_W, RULE, TEAL, ZEBRA
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfgen import canvas as pdf_canvas
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "AQUA_SURE_One_Page_Map.pdf")

MARGIN = 32
WIDTH = PAGE_W - 2 * MARGIN
ICE = colors.HexColor("#EAF8FC")
ORANGE = colors.HexColor("#E4572E")
SAND = colors.HexColor("#FFF6E0")
SAND_LINE = colors.HexColor("#E0A526")

CELL = ParagraphStyle("cell", parent=BODY, fontSize=7.8, leading=9.4, spaceAfter=0)
PATH = ParagraphStyle("path", parent=CELL, fontName="Arial-Bold", textColor=NAVY)
NUMBER = ParagraphStyle("number", parent=CELL, fontName="Arial-Bold", textColor=colors.white, alignment=1)
GROUP = ParagraphStyle("group", parent=CELL, fontName="Arial-Bold", fontSize=8.8, textColor=colors.white)
HEAD = ParagraphStyle("head", parent=CELL, fontName="Arial-Bold", textColor=colors.white, fontSize=8)
STEP = ParagraphStyle("step", parent=CELL, fontSize=8, leading=10, alignment=1)
SMALL = ParagraphStyle("small", parent=CELL, fontSize=7.3, leading=9)
SMALL_B = ParagraphStyle("smallb", parent=SMALL, fontName="Arial-Bold", textColor=NAVY)
TITLE = ParagraphStyle("title", fontName="Arial-Bold", fontSize=19, leading=23, textColor=colors.white)
SUB = ParagraphStyle("sub", fontName="Arial", fontSize=9, leading=12, textColor=colors.HexColor("#CFE9F2"))


def mark(text):
    """Escape the text, then turn [[word]] into bold."""
    return re.sub(r"\[\[(.+?)\]\]", r"<b>\1</b>", escape(text))


def P(text, style=CELL):
    return Paragraph(mark(text), style)


# Each group: (heading, [(job, menu path, what to press)]).
GROUPS = [
    ("MAAL KHARIDNA", [
        ("Supplier ko order dena", "Buying > Orders to suppliers",
         "[[New order to supplier]], bharein, [[Save]]. Phir order kholein: [[Approve]], supplier ke liye [[Print order]]."),
        ("Maal aa gaya: stock me lena", "Buying > Orders to suppliers > (order kholein)",
         "[[Receive stock]], Good quantity likhein, [[Save stock received]]."),
        ("Supplier ko paisa dena", "Buying > Payments to suppliers",
         "[[New payment to supplier]], [[Save payment]]."),
    ]),
    ("BOTTLE BANANA", [
        ("Bottle banane ka plan", "Making > Bottles made",
         "[[Plan bottles to make]]: upar [[What you can make now]] dekhein, phir Bottles to make likhein, [[Save]]."),
        ("Bottle ban gayi: likhna", "Making > Bottles made > (batch kholein)",
         "[[Mark bottles made]], Bottles made, Good, Bad bottles likhein (poore number), neeche [[Mark bottles made]]. Material stock se nikalta hai, good bottle stock me aati hai."),
    ]),
    ("BECHNA AUR PAISA LENA", [
        ("Bottle bechna (sale)", "Selling > Bills and orders > Sales",
         "[[New sale]], customer, item, quantity, [[Save]]."),
        ("Customer se paisa lena", "Selling > Customer accounts > Money received",
         "[[New money received]], customer chunein, [[Continue]], amount likhein, Put towards open bills me bill ke saamne rakam likhein, [[Save money received]]."),
        ("Khali bottle wapis aayi", "Empty bottles > Pending bottles", "[[Receive]], kitni aayi, [[Save]]."),
        ("Bhari bottle wapis aayi", "Sales > (sale kholein)", "[[Return goods]], [[Save return]]."),
        ("Customer ka order pehle likhna", "Selling > Bills and orders > Customer orders",
         "[[New customer order]]."),
    ]),
    ("KHARCHA", [
        ("Kharcha likhna", "Expenses and salary > Expenses",
         "[[New expense]], [[Save]], kharcha kholein, [[Approve]]. Paisa baad me dena ho to phir [[Pay]], [[Save payment]]."),
    ]),
    ("DEKHNA (kuch likhna nahi)", [
        ("Stock kitna hai", "Stock > Stock in godown", "Har godown aur item ka stock."),
        ("Kis customer ka kitna baqaya", "Selling > Customer accounts > Customer balances", "Customer par kitna baqaya hai."),
        ("Supplier ko kitna dena hai", "Reports > Money we owe", "Supplier ka baqaya."),
        ("Profit kitna hua", "Profit and production", "Profit aur bottle ka hisaab."),
        ("Hisaab theek hai ya nahi", "For accountant > Ledger check", "\"All accounts reconcile\" likha ho to theek."),
    ]),
    ("NAYA RECORD (kabhi kabhi)", [
        ("Naya customer ya supplier", "Setup > Customers  |  Setup > Suppliers",
         "[[New customer]] ya [[New supplier]], [[Save]]."),
        ("Nayi bottle size (jaise 1 L)", "Setup > Products > (product) > Edit",
         "[[Sizes and packaging]] me nayi row, [[Save]]. Phir Setup > Prices > [[New product price]] (Retail, Wholesale, Distributor)."),
        ("Nayi size ka material aur recipe", "Setup > Raw materials  |  Making > Recipes",
         "[[New raw material]] (bottle, cap, label); maal order karke stock me lein. Phir [[New recipe]] (100 bottle ka material), [[Save]], [[Approve]]. Approved recipe ke bina plan nahi banta."),
    ]),
]

MENU = [
    ("Buying", "Orders to suppliers, Stock received, Payments to suppliers"),
    ("Making", "Bottles made, Recipes, Quality checks"),
    ("Stock", "Stock in godown, Stock in and out"),
    ("Selling", "Sell, Bills and orders, Customer accounts"),
    ("Empty bottles", "Pending, With customers, In and out"),
    ("Delivery", "Salesman loads, Deliveries, Salesman shortages"),
    ("Expenses and salary", "Expenses, Salaries, Salary setup, Advances, Commission"),
    ("Setup", "Products, Prices, Raw materials, Customers, Suppliers, Employees, Vehicles, Godowns"),
    ("For accountant", "Journal entries, Chart of accounts, Month closing, Trial balance, Profit and loss, "
                       "Balance sheet, Ledger check, Activity log"),
]

COL_JOB, COL_PATH, COL_DO = 0.24, 0.30, 0.46


def header():
    inner = [Paragraph("AQUA SURE: kaam kahan se hota hai", TITLE),
             Spacer(1, 3),
             Paragraph(mark("Ek page ka naqsha: kaun sa kaam, kaun sa menu, kaun sa button. "
                            "Left menu ka naam pehle, phir upar ke tab ka naam."), SUB)]
    t = Table([[inner]], colWidths=[WIDTH])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), NAVY),
        ("LEFTPADDING", (0, 0), (-1, -1), 12),
        ("RIGHTPADDING", (0, 0), (-1, -1), 12),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    return t


def steps():
    labels = [
        "Left menu me group chunein (jaise Selling)",
        "Upar tab chunein (jaise Sales)",
        "Upar ka [[New ...]] button (ya record kholein aur uska button)",
        "Form bharein (* wale zaroori)",
        "[[Save]] dabayein aur thora ruken (test site par 5 se 15 second)",
    ]
    # Number badge above the text, five equal columns.
    data = [[Paragraph(str(i + 1), NUMBER) for i in range(5)], [P(t, STEP) for t in labels]]
    t = Table(data, colWidths=[WIDTH / 5] * 5)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), ORANGE),
        ("BACKGROUND", (0, 1), (-1, 1), ICE),
        ("LINEAFTER", (0, 0), (-2, -1), 1.2, colors.white),
        ("TOPPADDING", (0, 0), (-1, 0), 2),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 2),
        ("TOPPADDING", (0, 1), (-1, 1), 4),
        ("BOTTOMPADDING", (0, 1), (-1, 1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    return t


def main_table():
    widths = [WIDTH * COL_JOB, WIDTH * COL_PATH, WIDTH * COL_DO]
    data = [[Paragraph("Kaam", HEAD), Paragraph("Kahan se (left menu > tab)", HEAD), Paragraph("Phir kya dabayein", HEAD)]]
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("BOX", (0, 0), (-1, -1), 0.5, RULE),
        ("INNERGRID", (0, 0), (-1, -1), 0.4, RULE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 1.0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1.2),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
    ]
    row = 1
    for heading, jobs in GROUPS:
        data.append([Paragraph(heading, GROUP), "", ""])
        style += [("SPAN", (0, row), (-1, row)), ("BACKGROUND", (0, row), (-1, row), TEAL)]
        row += 1
        for index, (job, path, do) in enumerate(jobs):
            data.append([P(job), Paragraph(escape(path), PATH), P(do)])
            if index % 2:
                style.append(("BACKGROUND", (0, row), (-1, row), ZEBRA))
            row += 1
    t = Table(data, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle(style))
    return t


def menu_table():
    half = len(MENU) // 2
    widths = [WIDTH / 4] * 4
    rows = []
    for chunk in (MENU[:half], MENU[half:]):
        rows.append([[Paragraph(escape(name), SMALL_B), Paragraph(escape(items), SMALL)] for name, items in chunk])
    t = Table(rows, colWidths=widths)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), ICE),
        ("LINEAFTER", (0, 0), (-2, -1), 1.2, colors.white),
        ("LINEBELOW", (0, 0), (-1, 0), 1.2, colors.white),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
    ]))
    return t


def tips():
    lines = [
        mark("[[Shortcut:]] Home ke Quick actions (Plan bottles to make, New sale, Money received, New expense) seedha form "
             "kholte hain. Phone par left menu upar [[Menu]] button se khulta hai."),
        mark("[[Print aur PDF:]] Approved order, sale, receipt, return aur supplier payment par Print button hai; "
             "[[Print or save as PDF]] se PDF ban kar WhatsApp ya email se jata hai."),
        mark("[[Net na ho:]] nayi entry [[Waiting to send]] me ruki rehti hai aur net aane par khud chali jati hai; server mana "
             "kare to [[Needs attention]] me wajah ke saath. Approve, Pay, Receive stock, Mark bottles made ke liye net zaroori hai."),
        mark("[[Bottle poore number me:]] bottle ya pack ki ginti hamesha poora number hai (2.5 nahi); kg jaise material me decimal chalta hai. "
             "[[Ghalti ho to]] purani entry mat mitayein: usi page ka button (Return goods, Cancel, Edit) dabayein, ya accountant se poochein."),
        mark("[[Number ka matlab:]] PO order, GRN maal aaya, SP supplier ko paisa, PB bottle batch, SI sale, RCT paisa mila, SR return, EXP kharcha."),
    ]
    data = [[Paragraph(line, SMALL)] for line in lines]
    t = Table(data, colWidths=[WIDTH])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), SAND),
        ("LINEBEFORE", (0, 0), (0, -1), 3, SAND_LINE),
        ("TOPPADDING", (0, 0), (-1, -1), 1.0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1.0),
        ("LEFTPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, 0), 5),
        ("BOTTOMPADDING", (0, -1), (-1, -1), 5),
    ]))
    return t


def section_label(text):
    return Paragraph(escape(text), ParagraphStyle("lbl", parent=CELL, fontName="Arial-Bold", fontSize=9,
                                                  textColor=NAVY, spaceBefore=0, spaceAfter=0))


def footer(canv: pdf_canvas.Canvas, doc):
    canv.saveState()
    canv.setFont("Arial", 7)
    canv.setFillColor(GREY)
    canv.drawString(MARGIN, 20, "AQUA SURE | Business Management System | Menu aur button ke naam app ke code aur test site (14 Dec 2026) se milaye gaye hain")
    canv.restoreState()


def build():
    doc = BaseDocTemplate(
        OUT, pagesize=(PAGE_W, 842), leftMargin=MARGIN, rightMargin=MARGIN, topMargin=MARGIN, bottomMargin=32,
        title="AQUA SURE: kaam kahan se hota hai", subject="One-page map of jobs and menus",
        author="AQUA SURE", creator="AQUA SURE",
    )
    frame = Frame(MARGIN, 32, WIDTH, 842 - 2 * MARGIN, leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    doc.addPageTemplates([PageTemplate(id="one", frames=[frame], onPage=footer)])
    story = [
        header(),
        Spacer(1, 4),
        steps(),
        Spacer(1, 4),
        main_table(),
        Spacer(1, 4),
        section_label("Left menu aur tabs"),
        Spacer(1, 3),
        menu_table(),
        Spacer(1, 4),
        tips(),
    ]
    doc.build(story)
    return OUT


if __name__ == "__main__":
    print(build())
