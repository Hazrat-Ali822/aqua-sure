"""Shared ReportLab layout for the AQUA SURE specification documents.

Matches the look of the v1.0 PDFs: A4, Helvetica-style type (Arial), navy headings,
teal sub-headings, navy table headers with zebra rows, and a footer on every page.
"""
import os
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate,
    CondPageBreak,
    Frame,
    HRFlowable,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

FONTS = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
pdfmetrics.registerFont(TTFont("Arial", os.path.join(FONTS, "arial.ttf")))
pdfmetrics.registerFont(TTFont("Arial-Bold", os.path.join(FONTS, "arialbd.ttf")))
pdfmetrics.registerFont(TTFont("Mono", os.path.join(FONTS, "consola.ttf")))
pdfmetrics.registerFontFamily(
    "Arial", normal="Arial", bold="Arial-Bold", italic="Arial", boldItalic="Arial-Bold"
)

NAVY = colors.HexColor("#123047")
TEAL = colors.HexColor("#087E8B")
GREY = colors.HexColor("#52636D")
INK = colors.HexColor("#17252D")
RULE = colors.HexColor("#D5E0E4")
ZEBRA = colors.HexColor("#F4F7F8")

LEFT, RIGHT, TOP, BOTTOM = 57, 59, 50, 64
PAGE_W, PAGE_H = A4
TEXT_W = PAGE_W - LEFT - RIGHT
FOOTER = "AQUA SURE | Business Management System"

BODY = ParagraphStyle("body", fontName="Arial", fontSize=8.7, leading=12, textColor=INK, spaceAfter=6)
LABELLED = ParagraphStyle("labelled", parent=BODY, spaceAfter=1.5)
BULLET = ParagraphStyle(
    "bullet", parent=BODY, fontSize=8.5, leading=11.5, leftIndent=10, bulletIndent=1,
    bulletFontName="Arial", spaceAfter=4.5,
)
LEAD = ParagraphStyle("lead", parent=BODY, keepWithNext=1)
H1 = ParagraphStyle(
    "h1", fontName="Arial-Bold", fontSize=17, leading=21, textColor=NAVY, spaceBefore=10, spaceAfter=7,
)
H2 = ParagraphStyle(
    "h2", fontName="Arial-Bold", fontSize=12, leading=15, textColor=TEAL, spaceBefore=5, spaceAfter=5,
)
CELL = ParagraphStyle("cell", fontName="Arial", fontSize=7.2, leading=9.2, textColor=INK)
HEAD = ParagraphStyle("head", parent=CELL, fontName="Arial-Bold", textColor=colors.white)
CODE = ParagraphStyle("code", fontName="Mono", fontSize=6.6, leading=8.3, textColor=INK)
NOTE = ParagraphStyle("note", fontName="Arial", fontSize=7.3, leading=9.5, textColor=GREY, spaceAfter=6)
KICKER = ParagraphStyle("kicker", fontName="Arial", fontSize=12, leading=15, textColor=GREY, alignment=TA_CENTER)
TITLE = ParagraphStyle("title", fontName="Arial-Bold", fontSize=27, leading=32, textColor=NAVY, alignment=TA_CENTER)
META = ParagraphStyle("meta", parent=KICKER, leading=18)


def _footer(canvas, doc):
    canvas.saveState()
    canvas.setStrokeColor(RULE)
    canvas.setLineWidth(0.6)
    canvas.line(LEFT, 46, PAGE_W - RIGHT, 46)
    canvas.setFont("Arial", 7)
    canvas.setFillColor(GREY)
    canvas.drawString(LEFT, 34, FOOTER)
    canvas.drawRightString(PAGE_W - RIGHT, 34, f"Page {doc.page}")
    canvas.restoreState()


class SpecDocument:
    """Collects flowables for one specification PDF and builds it."""

    def __init__(self, path, title, subject):
        self.path = path
        self.title = title
        self.subject = subject
        self.story = []

    def title_page(self, title, subtitle, meta, note):
        s = self.story
        s += [
            Spacer(1, 85),
            Paragraph("AQUA SURE", KICKER),
            Spacer(1, 8),
            Paragraph(escape(title), TITLE),
            Spacer(1, 12),
            HRFlowable(width=204, thickness=2, color=TEAL, hAlign="CENTER"),
            Spacer(1, 14),
            Paragraph(escape(subtitle), KICKER),
            Spacer(1, 40),
        ]
        for label, value in meta:
            s.append(Paragraph(f"<b>{escape(label)}:</b> {escape(value)}", META))
        s += [Spacer(1, 150), Paragraph(escape(note), NOTE), PageBreak()]

    # Headings reserve room below them instead of using keepWithNext, so a long table
    # after a heading can split across pages rather than jumping whole to the next page.
    def h1(self, text):
        self.story += [CondPageBreak(110), Paragraph(escape(text), H1)]

    def h2(self, text):
        self.story += [CondPageBreak(80), Paragraph(escape(text), H2)]

    def p(self, text):
        self.story.append(Paragraph(escape(text), BODY))

    def lead(self, text):
        """A short line that introduces the next table and stays on its page."""
        self.story.append(Paragraph(escape(text), LEAD))

    def note(self, text):
        self.story.append(Paragraph(escape(text), NOTE))

    def labelled(self, label, text):
        self.story.append(Paragraph(f"<b>{escape(label)}</b>: {escape(text)}", LABELLED))

    def bullets(self, items):
        for item in items:
            self.story.append(Paragraph(escape(item), BULLET, bulletText="\u2022"))

    def table(self, headers, rows, widths):
        data = [[Paragraph(escape(h), HEAD) for h in headers]]
        data += [[Paragraph(escape(c), CELL) for c in row] for row in rows]
        t = Table(data, colWidths=[w * TEXT_W for w in widths], repeatRows=1)
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), NAVY),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, ZEBRA]),
            ("BOX", (0, 0), (-1, -1), 0.5, RULE),
            ("INNERGRID", (0, 0), (-1, -1), 0.5, RULE),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ]))
        self.story += [t, Spacer(1, 9)]

    def code(self, text):
        lines = text.strip("\n").split("\n")
        data = [[Paragraph(escape(line) or "&nbsp;", CODE)] for line in lines]
        t = Table(data, colWidths=[TEXT_W - 30], hAlign="RIGHT")
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), ZEBRA),
            ("BOX", (0, 0), (-1, -1), 0.5, RULE),
            ("TOPPADDING", (0, 0), (-1, -1), 0),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ("TOPPADDING", (0, 0), (-1, 0), 6),
            ("BOTTOMPADDING", (0, -1), (-1, -1), 6),
            ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ]))
        self.story += [t, Spacer(1, 9)]

    def build(self):
        doc = BaseDocTemplate(
            self.path, pagesize=A4,
            leftMargin=LEFT, rightMargin=RIGHT, topMargin=TOP, bottomMargin=BOTTOM,
            title=self.title, subject=self.subject, author="AQUA SURE", creator="AQUA SURE",
        )
        frame = Frame(
            LEFT, BOTTOM, TEXT_W, PAGE_H - TOP - BOTTOM, id="body",
            leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0,
        )
        doc.addPageTemplates([PageTemplate(id="page", frames=[frame], onPage=_footer)])
        doc.build(self.story)
        return self.path
