"""Crops and numbers the screenshots in demo_screens/ for AQUA_SURE_Demo_Guide.pdf.

Each entry in SHOTS says which part of a screenshot to keep (crop = x0, y0, x1, y1 in the
original pixels) and where to put the numbered badges (x, y, number, in original pixels).
The badge numbers match the numbered rows printed under each picture in the guide.
"""

import os
import tempfile

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "demo_screens")
OUT = tempfile.mkdtemp(prefix="aquasure_demo_")
FONTS = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
BADGE = (228, 87, 46)
SCALE = 2

# 800 px wide screenshots keep the page only (no sidebar): x from 215 to 782.
PAGE = 215, 782

SHOTS = {
    "home": dict(
        file="s01_home.jpg",
        crop=(0, 0, 800, 640),
        badges=[(11, 157, 1), (12, 117, 2), (219, 206, 3), (219, 353, 4), (219, 560, 5)],
    ),
    "customers": dict(
        file="s26_customers.jpg",
        crop=(PAGE[0], 48, PAGE[1], 600),
        badges=[(626, 80, 1), (667, 353, 2)],
    ),
    "po_new": dict(
        file="s02_po_new.jpg",
        crop=(PAGE[0], 150, PAGE[1], 760),
        badges=[(239, 180, 1), (495, 180, 2), (239, 278, 3), (254, 587, 4), (468, 587, 5), (601, 587, 6)],
    ),
    "po_detail": dict(
        file="s03_po_detail.jpg",
        crop=(PAGE[0], 48, PAGE[1], 480),
        badges=[(248, 118, 1), (247, 146, 2), (239, 405, 3)],
    ),
    "receive": dict(
        file="s04_receive.jpg",
        crop=(PAGE[0], 190, PAGE[1], 735),
        badges=[(239, 221, 1), (501, 221, 2), (523, 531, 3), (643, 531, 4), (251, 678, 5)],
    ),
    "grn_detail": dict(
        file="s05_grn_detail.jpg",
        crop=(PAGE[0], 48, PAGE[1], 640),
        badges=[(239, 179, 1), (502, 230, 2), (502, 281, 3)],
    ),
    "pay_supplier": dict(
        file="s06_pay_supplier_new.jpg",
        crop=(PAGE[0], 55, PAGE[1], 690),
        badges=[(239, 221, 1), (501, 221, 2), (239, 301, 3), (501, 301, 4), (239, 400, 5), (251, 621, 6)],
    ),
    "batch_new": dict(
        file="s09_batch_new.jpg",
        crop=(PAGE[0], 150, PAGE[1], 800),
        badges=[(239, 181, 1), (239, 404, 2), (495, 404, 3), (239, 518, 4), (495, 518, 5), (239, 599, 6)],
    ),
    "batch_detail": dict(
        file="s10_batch_detail.jpg",
        crop=(PAGE[0], 48, PAGE[1], 620),
        badges=[(239, 282, 1), (239, 402, 2), (496, 401, 3), (496, 452, 4), (239, 522, 5), (239, 574, 6)],
    ),
    "sale_new": dict(
        file="s11_sale_new.jpg",
        crop=(PAGE[0], 170, PAGE[1], 840),
        badges=[
            (239, 255, 1), (495, 255, 2), (239, 333, 3), (239, 555, 4),
            (495, 555, 5), (495, 635, 6), (254, 800, 7), (468, 800, 8),
        ],
    ),
    "sale_detail": dict(
        file="s12_sale_detail.jpg",
        crop=(PAGE[0], 48, PAGE[1], 620),
        badges=[(252, 146, 1), (339, 146, 2), (471, 146, 3), (239, 509, 4), (239, 303, 5)],
    ),
    "money_choose": dict(
        file="s14_money_choose_customer.jpg",
        crop=(150, 40, 560, 260),
        badges=[(166, 142, 1), (176, 197, 2)],
        radius=7,
    ),
    "money_form": dict(
        file="s13_money_received_form.jpg",
        crop=(PAGE[0], 215, PAGE[1], 790),
        badges=[(239, 230, 1), (501, 230, 2), (239, 311, 3), (253, 560, 4), (252, 726, 5)],
    ),
    "receipt_detail": dict(
        file="s15_receipt_detail.jpg",
        crop=(PAGE[0], 60, PAGE[1], 670),
        badges=[(239, 231, 1), (239, 384, 2), (237, 534, 3)],
    ),
    "return_form": dict(
        file="s16_return_form.jpg",
        crop=(PAGE[0], 70, PAGE[1], 710),
        badges=[(239, 202, 1), (501, 202, 2), (239, 284, 3), (501, 284, 4), (619, 431, 5), (711, 431, 6), (252, 646, 7)],
    ),
    "returns_list": dict(
        file="s17_returns_list.jpg",
        crop=(150, 40, 560, 280),
        badges=[],
    ),
    "expense_new": dict(
        file="s18_expense_new.jpg",
        crop=(PAGE[0], 150, PAGE[1], 800),
        badges=[
            (239, 255, 1), (501, 255, 2), (239, 335, 3), (501, 335, 4), (239, 435, 5),
            (501, 435, 6), (239, 515, 7), (239, 629, 8), (251, 729, 9),
        ],
    ),
    "expense_detail": dict(
        file="s20_expense_detail.jpg",
        crop=(PAGE[0], 48, PAGE[1], 590),
        badges=[(697, 92, 1), (502, 319, 2), (502, 471, 3), (239, 523, 4)],
    ),
    "stock": dict(
        file="s21_stock_in_godown.jpg",
        crop=(PAGE[0], 60, PAGE[1], 640),
        badges=[(446, 246, 1), (425, 319, 2), (222, 411, 3), (567, 449, 4), (651, 449, 5)],
    ),
    "balances": dict(
        file="s22_customer_balances.jpg",
        crop=(PAGE[0], 48, PAGE[1], 500),
        badges=[(424, 296, 1), (540, 296, 2), (652, 296, 3)],
    ),
    "profit": dict(
        file="s24_profit_production.jpg",
        crop=(PAGE[0], 48, PAGE[1], 660),
        badges=[(236, 198, 1), (236, 370, 2), (236, 408, 3), (236, 485, 4), (236, 602, 5)],
    ),
    "ledger": dict(
        file="s25_ledger_check.jpg",
        crop=(PAGE[0], 48, PAGE[1], 480),
        badges=[(244, 235, 1)],
    ),
    "recipes": dict(
        file="s08_recipes.jpg",
        crop=(PAGE[0], 48, PAGE[1], 650),
        badges=[(253, 160, 1), (486, 359, 2), (567, 359, 3)],
    ),
    "reports": dict(
        file="s23_reports.jpg",
        crop=(PAGE[0], 48, PAGE[1], 580),
        badges=[],
    ),
}


def prepare(name):
    """Returns (path, width, height) of the cropped and numbered picture."""
    spec = SHOTS[name]
    image = Image.open(os.path.join(SRC, spec["file"])).convert("RGB")
    x0, y0, x1, y1 = spec["crop"]
    image = image.crop((x0, y0, x1, y1))
    image = image.resize((image.width * SCALE, image.height * SCALE), Image.LANCZOS)
    draw = ImageDraw.Draw(image)
    radius = spec.get("radius", 10) * SCALE
    font = ImageFont.truetype(os.path.join(FONTS, "arialbd.ttf"), int(radius * 1.25))
    for x, y, number in spec["badges"]:
        cx, cy = (x - x0) * SCALE, (y - y0) * SCALE
        draw.ellipse([cx - radius - 4, cy - radius - 4, cx + radius + 4, cy + radius + 4], fill="white")
        draw.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], fill=BADGE)
        draw.text((cx, cy), str(number), font=font, fill="white", anchor="mm")
    path = os.path.join(OUT, name + ".jpg")
    image.save(path, quality=90)
    return path, image.width, image.height
