"""Build the AQUA SURE company profile PDF.

    python source/company_profile/build.py

Reads the pictures in ./img, lays the pages out in HTML and prints them to
docs/AQUA_SURE_Company_Profile.pdf with Microsoft Edge (or Chrome).
Page text lives in this file. Facts the owner has not given (names, year, clients,
address, licences) are deliberately left out rather than filled in.
"""

import re
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
STATIC = ROOT / "aquasure" / "static"
OUT = ROOT / "docs" / "AQUA_SURE_Company_Profile.pdf"
BROWSERS = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
)
PHONE = "0349 1804120"
TAGLINE = "Clean water is Life"  # printed on the owner's bottle labels

ICON_TEMPLATE = (ROOT / "aquasure" / "templates" / "website" / "_icon.html").read_text("utf-8")


def icon(name):
    found = re.search(rf'name == "{name}" %}}(.*?){{% (?:elif|endif)', ICON_TEMPLATE, re.DOTALL)
    return (
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" '
        f'stroke-linecap="round" stroke-linejoin="round">{found[1]}</svg>'
    )


def badge(name, extra=""):
    return f'<span class="badge {extra}">{icon(name)}</span>'


def img(name):
    return (HERE / "img" / name).as_uri()


def product(name):
    return (STATIC / "img" / "products" / f"{name}.webp").as_uri()


DROP = '<path d="M12 1C12 1 2 14 2 22a10 10 0 0 0 20 0C22 14 12 1 12 1Z"'


def wordmark(size, cls=""):
    return (
        f'<span class="wordmark {cls}" style="font-size:{size}pt">Aqu<span class="a">a'
        f'<svg viewBox="0 0 24 34">{DROP} fill="#54C8E8" stroke="currentColor" stroke-width="2.5"/>'
        "</svg></span> Sure</span>"
    )


def rings(position):
    circles = "".join(
        f'<circle cx="150" cy="150" r="{r}" fill="none" stroke="#0796C7" stroke-width="{w}"/>'
        for r, w in ((40, 9), (68, 1.5), (88, 6), (112, 1), (134, 3), (148, 1))
    )
    return f'<svg class="rings {position}" viewBox="0 0 300 300">{circles}</svg>'


def wave(cls, fill, line="#54C8E8"):
    return (
        f'<svg class="wave {cls}" viewBox="0 0 800 120" preserveAspectRatio="none">'
        f'<path d="M0 62C150 112 300 112 440 62S690 4 800 34V120H0Z" fill="{fill}"/>'
        f'<path d="M0 62C150 112 300 112 440 62S690 4 800 34" fill="none" stroke="{line}" stroke-width="7"/>'
        "</svg>"
    )


def rule():
    return f'<div class="rule"><i></i><svg viewBox="0 0 24 34">{DROP} fill="#0796C7"/></svg><i></i></div>'


def trio(cls=""):
    items = (("drop", "Purified"), ("shield", "Quality-checked"), ("truck", "Delivered"))
    return (
        f'<div class="trio {cls}">'
        + "".join(f"<div>{badge(n, 'ring')}<span>{t}</span></div>" for n, t in items)
        + "</div>"
    )


def page(body, cls="", mark=True, deco=True):
    decoration = rings("tl") + rings("br") if deco else ""
    brand = wordmark(19, "corner") if mark else ""
    return f'<section class="page {cls}">{decoration}{brand}{body}</section>'


def title(script, big):
    return f'<header class="title"><h2>{big}</h2><p class="script">{script}</p>{rule()}</header>'


def rows(items):
    return (
        '<ul class="rows">'
        + "".join(f"<li>{badge(n)}<div><b>{h}</b><p>{t}</p></div></li>" for n, h, t in items)
        + "</ul>"
    )


def strip(pictures):
    return (
        '<div class="strip">'
        + "".join(f'<img src="{img(p)}" style="object-position:{pos}">' for p, pos in pictures)
        + "</div>"
    )


def footer_band():
    return '<div class="band"><span>Purified</span><span>Quality-checked</span><span>Delivered</span></div>'


def cover():
    return page(
        f"""<div class="cover-top">{wordmark(66, "hero-mark")}
<p class="sub">BOTTLED DRINKING WATER</p>{rule()}<p class="tag">Pure Water. Pure Confidence.</p></div>
<img class="cover-photo" src="{img("pour.jpg")}">
<div class="cover-foot">{wave("cover-wave", "#063B5C")}<h1>COMPANY PROFILE</h1>{rule()}{trio()}
<p class="script light">{TAGLINE}</p></div>""",
        "cover",
        mark=False,
        deco=False,
    )


def philosophy():
    return page(
        f"""<img class="top-photo" src="{img("glass.jpg")}">{wave("mid", "#F4FBFD")}
<div class="philo">{wordmark(34)}<h2>Our philosophy</h2>{rule()}
<p>is to give every home and office<br>water that is clean, checked<br>and on time,<br>
with a clear record of every bottle</p><p class="quote">&ldquo; water you can be sure of &rdquo;</p></div>
<div class="dark-foot">{trio()}<p class="script light">{TAGLINE}</p></div>""",
        "plain",
        mark=False,
        deco=False,
    )


def welcome():
    return page(
        f"""<div class="center-mark">{wordmark(44)}<h2 class="spaced">WELCOME MESSAGE</h2></div>
<div class="message"><p><b>Dear customer,</b></p>
<p>Water is the one thing every home and office needs every single day. At AQUA SURE we treat that
as a responsibility, not just a sale.</p>
<p>We run our own production plant, so filtration, purification, checking and bottling stay under our
control. Every batch is checked and recorded before it leaves us.</p>
<p>Our route team brings full bottles to your door and collects the empty ones in the same visit, on a
schedule that suits you.</p>
<p>Thank you for trusting us with the water you drink. We look forward to serving you.</p>
<p class="sign">Sincerely,<br><b>The AQUA SURE Team</b></p></div>
<p class="script corner-tag">{TAGLINE}</p>"""
    )


def story():
    stats = (
        ("layers", "6", "Production steps", "from source to delivery"),
        ("home", "Own", "Production plant", "purified and bottled by us"),
        ("shield", "Every", "Batch checked", "and recorded before release"),
    )
    side = "".join(
        f"<div>{badge(n, 'ring')}<b>{v}</b><strong>{h}</strong><small>{s}</small></div>"
        for n, v, h, s in stats
    )
    return page(
        f"""<h2 class="story-title">&hellip;is a <em>story</em></h2>{rule()}
<div class="story"><aside>{side}</aside><div class="story-text">
<p><b>AQUA SURE</b> is a bottled drinking water business that purifies, bottles and delivers from its
own production plant. From the 19 litre dispenser bottle to the 500 ml bottle you carry with you, we
supply water for every part of the day.</p>
<p>We control the full journey: source water comes in through a controlled intake, passes through
filtration and purification, is checked, filled into clean bottles and sealed.</p></div>
<div class="story-pics"><img src="{img("bottles-line.jpg")}"><img src="{img("duo.jpg")}"></div></div>
<div class="wide-pic"><img src="{img("drink.jpg")}">{footer_band()}</div>
<p class="note">Representative images are used for the production line and lifestyle pictures.</p>"""
    )


def values():
    items = (
        ("drop", "<b>Purity</b> in every bottle"),
        ("shield", "<b>Quality</b> checked batch by batch"),
        ("sparkle", "<b>Hygienic</b> cleaning, filling and sealing"),
        ("clock", "<b>On-time</b> scheduled delivery"),
        ("exchange", "Easy <b>bottle exchange</b>"),
        ("clipboard", "<b>Clear records</b> of every visit"),
        ("users", "Long-term <b>partnership and trust</b>"),
    )
    listed = "".join(f"<li>{badge(n)}<span>{t}</span></li>" for n, t in items)
    return page(
        f"""<img class="full" src="{img("pour.jpg")}"><div class="shade"></div>
<h2 class="values-title">&hellip;our<br>values</h2><ul class="values">{listed}</ul>""",
        "dark",
        deco=False,
    )


def process():
    steps = (
        ("Source water intake", "Water enters the plant through a controlled intake and is pre-filtered.",
         "intake.jpg"),
        ("Multi-stage filtration", "Sediment and carbon stages remove particles, odour and impurities.",
         "filter.jpg"),
        ("Purification", "Purification and disinfection stages prepare the water for bottling.", "bubbles.jpg"),
        ("Quality checks", "Every production batch is checked and recorded before it is released.",
         "clear.jpg"),
        ("Hygienic bottling", "Bottles are cleaned, filled and sealed in a controlled filling area.",
         "tap.jpg"),
        ("Sealed delivery", "Sealed bottles go to our warehouse and out on scheduled delivery routes.",
         "truck.jpg"),
    )
    cards = "".join(
        f'<article><img src="{img(p)}"><span>{n:02d}</span><h3>{h}</h3><p>{t}</p></article>'
        for n, (h, t, p) in enumerate(steps, 1)
    )
    return page(
        f"""{title("from source to sealed bottle", "OUR PROCESS")}<div class="steps">{cards}</div>
<p class="note">Representative images; the delivery picture is an illustration.</p>"""
    )


def quality():
    record = (
        ("Batch", "Recorded with date and shift"),
        ("Materials used", "Bottles, caps and labels"),
        ("Quality checks", "Recorded before release"),
        ("Accepted output", "Moved to finished stock"),
        ("Rejected output", "Kept out of sale"),
    )
    table = "".join(f"<tr><th>{k}</th><td>{v}</td></tr>" for k, v in record)
    listed = rows(
        (
            ("flask", "Batch checks", "Each production batch is checked and its results are recorded."),
            ("sparkle", "Hygienic filling", "Bottles are cleaned before filling, in a controlled area."),
            ("lock", "Sealed bottles", "Every bottle is capped and sealed and reaches you unopened."),
            ("route", "Traceable delivery", "Stock is recorded from the warehouse to the customer."),
        )
    )
    return page(
        f"""{title("checked, recorded, traceable", "QUALITY")}{listed}
<div class="record"><h3>What we record for every batch</h3><table>{table}</table></div>
{footer_band()}"""
    )


def products():
    cards = (
        ("19-litre", "19 Litre Dispenser Bottle", "Returnable &middot; Homes and offices", "big"),
        ("purple-1500ml", "1.5 Litre, Purple Label", "Daily use and meetings", ""),
        ("blue-1500ml", "1.5 Litre, Blue Label", "Daily use and meetings", ""),
        ("purple-500ml", "500 ml, Purple Label", "On the go and events", ""),
        ("blue-500ml", "500 ml, Blue Label", "On the go and events", ""),
    )
    shown = "".join(
        f'<figure class="{c}"><img src="{product(p)}"><figcaption><b>{n}</b><span>{a}</span></figcaption></figure>'
        for p, n, a, c in cards
    )
    family = (
        f'<figure><img src="{img("family.jpg")}" class="photo"><figcaption><b>Large Family Bottle</b>'
        "<span>Kitchens and households</span></figcaption></figure>"
    )
    return page(f'{title("a size for every need", "OUR PRODUCTS")}<div class="products">{shown}{family}</div>')


def service(number, heading, badge_name, text, extends, pictures):
    listed = "".join(f"<li>{badge(n, 'ring')}<span>{t}</span></li>" for n, t in extends)
    return page(
        f"""{title("water at your doorstep", "SERVICES")}
<div class="ribbon">{badge(badge_name)}<span>{number}) {heading}</span></div>
<p class="intro">{text}</p><h4>OUR SERVICE INCLUDES</h4><ul class="extends">{listed}</ul>
{strip(pictures)}{footer_band()}"""
    )


def home_service():
    return service(
        "i",
        "HOME DELIVERY",
        "home",
        "Regular 19 litre deliveries for your dispenser, with bottle exchange in the same visit, "
        "so you never run dry. Choose daily, weekly or on-demand delivery.",
        (
            ("drop", "19 litre dispenser bottles"),
            ("exchange", "Empty bottle collection"),
            ("calendar", "Daily or weekly schedule"),
            ("phone", "On-demand orders"),
            ("store", "1.5 L and 500 ml bottles"),
            ("clipboard", "A record of every visit"),
        ),
        (("duo.jpg", "50% 60%"), ("drink.jpg", "60% 40%"), ("purple-shot.jpg", "50% 55%")),
    )


def business_service():
    return service(
        "ii",
        "BUSINESS, EVENTS AND PARTNERS",
        "building",
        "Scheduled supply for offices, schools, clinics and shops; cartons of personal bottles for "
        "weddings, events and functions; and supply for retailers and distributors who want to stock "
        "AQUA SURE.",
        (
            ("building", "Offices and schools"),
            ("shield", "Clinics and hospitals"),
            ("users", "Weddings and events"),
            ("layers", "Bulk and carton orders"),
            ("store", "Retail supply"),
            ("route", "Distribution partners"),
        ),
        (("blue-1.jpg", "50% 40%"), ("blue-3.jpg", "50% 35%"), ("family.jpg", "50% 50%")),
    )


def full_picture():
    return page(f'<img class="full" src="{img("hero-blue.jpg")}">', "dark", mark=False, deco=False)


def gallery(script, pictures, cls=""):
    shown = "".join(f'<img src="{img(p)}" style="object-position:{pos}">' for p, pos in pictures)
    return page(f'<h3 class="gallery-title">&hellip;{script}</h3><div class="gallery {cls}">{shown}</div>')


def how_it_works():
    listed = rows(
        (
            ("message", "1. Send an enquiry", "Tell us your area, the bottles you need and how often."),
            ("route", "2. We plan your route", "Our team confirms your delivery day and adds you to a route."),
            ("exchange", "3. Delivery and exchange", "We deliver full bottles and collect empties."),
            ("clipboard", "4. Everything recorded", "Bottles, exchanges and payments are recorded."),
        )
    )
    return page(
        f"""{title("four simple steps", "HOW IT WORKS")}{listed}
<img class="truck" src="{img("truck.jpg")}">
<div class="call">{badge("phone")}<div><small>Call us to start your delivery</small><b>{PHONE}</b></div></div>
{footer_band()}"""
    )


def back():
    listed = "".join(
        f"<li>{badge(n)}<span>{t}</span></li>"
        for n, t in (
            ("phone", PHONE),
            ("drop", "Bottled drinking water: 19 L, family, 1.5 L and 500 ml"),
            ("truck", "Home, office, event and retail supply"),
        )
    )
    return page(
        f"""<div class="back-body">{wordmark(62, "hero-mark")}<p class="script light">{TAGLINE}</p>
<h2>CONTACT US</h2><ul class="contact">{listed}</ul></div>
<div class="back-bottles"><img src="{product("19-litre")}"><img src="{product("purple-1500ml")}">
<img src="{product("purple-500ml")}"></div>{wave("back-wave", "#0796C7")}""",
        "back",
        mark=False,
        deco=False,
    )


CSS = """
@page { size: 791.25pt 1118.25pt; margin: 0 }
* { margin: 0; padding: 0; box-sizing: border-box; -webkit-print-color-adjust: exact; print-color-adjust: exact }
body { font-family: Inter, "Segoe UI", sans-serif; color: #183747; font-size: 15pt; line-height: 1.55 }
h1, h2, h3, h4, b, strong, .wordmark { font-family: Manrope, "Segoe UI", sans-serif }
.page { width: 791.25pt; height: 1118.25pt; position: relative; overflow: hidden; background: #F4FBFD;
  break-after: page }
.page:last-child { break-after: auto }
img { display: block; object-fit: cover }
.rings { position: absolute; width: 300pt; height: 300pt; opacity: .09 }
.rings.tl { left: -150pt; top: -40pt } .rings.br { right: -130pt; bottom: -110pt }
.wordmark { font-weight: 800; color: #063B5C; white-space: nowrap; letter-spacing: -.02em; line-height: 1.2 }
.wordmark .a { position: relative; display: inline-block }
.wordmark .a svg { position: absolute; width: .42em; height: .6em; left: 52%; bottom: .82em }
.wordmark.corner { position: absolute; top: 24pt; right: 34pt; z-index: 3 }
.script { font-family: "Dancing Script", "Segoe Script", cursive; font-size: 27pt; color: #0796C7;
  line-height: 1.3 }
.script.light { color: #8FE0F5 }
.rule { display: flex; align-items: center; justify-content: center; gap: 8pt; margin: 8pt 0 }
.rule i { width: 74pt; height: 1.5pt; background: #54C8E8 } .rule svg { width: 9pt; height: 13pt }
.badge { display: inline-flex; flex: none; align-items: center; justify-content: center; width: 42pt;
  height: 42pt; border-radius: 50%; background: #063B5C; color: #fff }
.badge svg { width: 23pt; height: 23pt }
.badge.ring { background: transparent; border: 1.5pt solid #0796C7; color: #0796C7 }
.trio { display: flex; justify-content: center; gap: 46pt }
.trio div { display: flex; flex-direction: column; align-items: center; gap: 7pt; color: #fff; width: 100pt;
  font-size: 12pt }
.trio .badge.ring { border-color: #54C8E8; color: #54C8E8; width: 50pt; height: 50pt }
.wave { position: absolute; left: 0; width: 100%; display: block }
.band { position: absolute; left: 0; right: 0; bottom: 0; height: 58pt; background: #063B5C; color: #fff;
  display: flex; align-items: center; justify-content: space-around; font-size: 13pt; font-weight: 600;
  letter-spacing: .12em; text-transform: uppercase; z-index: 2 }
.title { text-align: center; padding-top: 62pt }
.title h2 { font-size: 46pt; font-weight: 800; color: #063B5C; line-height: 1.1 }
.note { position: absolute; bottom: 70pt; left: 0; right: 0; text-align: center; font-size: 10pt; color: #5A7585 }

.cover-top { text-align: center; padding-top: 42pt }
.hero-mark { display: inline-block; margin-top: 8pt }
.sub { letter-spacing: .32em; font-weight: 600; color: #0796C7; font-size: 16pt }
.tag { font-style: italic; font-size: 16pt }
.cover-photo { position: absolute; top: 270pt; left: 0; width: 100%; height: 520pt; object-position: 50% 58% }
.cover-foot { position: absolute; left: 0; right: 0; bottom: 0; height: 350pt; background: #063B5C;
  text-align: center; color: #fff; padding-top: 22pt }
.cover-wave { top: -92pt; height: 93pt }
.cover-foot h1 { font-size: 40pt; font-weight: 800; letter-spacing: .08em; margin-top: 4pt }
.cover-foot .trio { margin-top: 20pt } .cover-foot .script { margin-top: 16pt }

.top-photo { width: 100%; height: 496pt; object-position: 50% 45% }
.wave.mid { top: 408pt; height: 93pt }
.philo { text-align: center; padding-top: 16pt }
.philo h2 { font-size: 44pt; color: #063B5C; margin-top: 8pt; line-height: 1.15 }
.philo p { font-size: 21pt; font-weight: 600; color: #063B5C; margin-top: 8pt; line-height: 1.5 }
.philo p.quote { font-family: "Dancing Script", "Segoe Script", cursive; font-size: 34pt; color: #0796C7;
  margin-top: 16pt }
.dark-foot { position: absolute; left: 0; right: 0; bottom: 0; height: 160pt; background: #063B5C;
  padding-top: 22pt; text-align: center }
.dark-foot .script { font-size: 20pt; margin-top: 2pt }

.center-mark { text-align: center; padding-top: 80pt }
.spaced { font-size: 30pt; letter-spacing: .08em; color: #063B5C; margin-top: 22pt }
.message { margin: 34pt 78pt 0; background: #063B5C; color: #fff; border-radius: 18pt; padding: 44pt 48pt;
  text-align: center; font-size: 17pt; line-height: 1.6; position: relative }
.message p + p { margin-top: 18pt } .message .sign { color: #8FE0F5; margin-top: 28pt }
.corner-tag { position: absolute; right: 60pt; bottom: 60pt }

.story-title { font-size: 48pt; color: #063B5C; text-align: center; padding-top: 58pt; line-height: 1.1 }
.story-title em { color: #0796C7 }
.story { display: grid; grid-template-columns: 150pt 1fr 210pt; gap: 22pt; margin: 18pt 40pt 0 }
.story aside { background: #EAF8FC; border-radius: 16pt; padding: 8pt 8pt }
.story aside div { text-align: center; padding: 18pt 0; display: flex; flex-direction: column;
  align-items: center; border-bottom: 1pt solid #BFE6F2 }
.story aside div:last-child { border: 0 }
.story aside b { font-size: 30pt; color: #063B5C; line-height: 1.2; margin-top: 6pt }
.story aside strong { font-size: 11.5pt; color: #063B5C }
.story aside small { font-size: 9.5pt; color: #0796C7; line-height: 1.4 }
.story-text { font-size: 13.5pt; line-height: 1.75 } .story-text p + p { margin-top: 14pt }
.story-pics img { width: 210pt; height: 214pt; border-radius: 10pt; margin-bottom: 14pt }
.wide-pic { position: absolute; left: 0; right: 0; bottom: 0; height: 388pt }
.wide-pic > img { width: 100%; height: 330pt; object-position: 50% 30% }
.wide-pic + .note { bottom: auto; top: 692pt; font-size: 9.5pt }

.full { position: absolute; inset: 0; width: 100%; height: 100% }
.page.dark { background: #063B5C }
.dark .wordmark.corner { color: #fff }
.shade { position: absolute; inset: 0; background: rgba(6, 59, 92, .55) }
.values-title { position: relative; color: #fff; text-align: center; font-size: 54pt; line-height: 1.05;
  padding-top: 110pt }
.values { position: relative; list-style: none; margin: 40pt 130pt 0; background: rgba(244, 251, 253, .95);
  border-radius: 22pt; padding: 18pt 30pt }
.values li { display: flex; align-items: center; gap: 20pt; padding: 15pt 0; border-bottom: 1pt solid #CDEAF4 }
.values li:last-child { border: 0 } .values span:last-child { font-size: 16pt }

.steps { display: grid; grid-template-columns: 1fr 1fr; gap: 18pt 22pt; margin: 22pt 62pt 0 }
.steps article { position: relative; background: #fff; border: 1pt solid #CDEAF4; border-radius: 14pt;
  overflow: hidden; height: 252pt }
.steps img { width: 100%; height: 140pt }
.steps span { position: absolute; top: 118pt; left: 16pt; width: 44pt; height: 44pt; border-radius: 50%;
  background: #0796C7; color: #fff; font-weight: 700; display: flex; align-items: center;
  justify-content: center; border: 3pt solid #fff }
.steps h3 { font-size: 16pt; color: #063B5C; padding: 27pt 16pt 2pt }
.steps p { font-size: 11.5pt; padding: 0 16pt; line-height: 1.5 }

.rows { list-style: none; margin: 30pt 90pt 0 }
.rows li { display: flex; gap: 20pt; align-items: center; background: #fff; border: 1pt solid #CDEAF4;
  border-radius: 14pt; padding: 16pt 20pt; margin-bottom: 13pt }
.rows b { font-size: 17pt; color: #063B5C } .rows p { font-size: 12.5pt }
.record { margin: 18pt 90pt 0; background: #063B5C; border-radius: 16pt; padding: 22pt 30pt; color: #fff }
.record h3 { font-size: 18pt; margin-bottom: 8pt }
.record table { width: 100%; border-collapse: collapse; font-size: 13pt }
.record th, .record td { text-align: left; padding: 9pt 0; border-top: 1pt solid rgba(255,255,255,.2) }
.record th { font-weight: 600; color: #8FE0F5 } .record td { text-align: right }

.products { display: grid; grid-template-columns: repeat(3, 1fr); gap: 20pt; margin: 30pt 46pt 0 }
.products figure { background: #fff; border: 1pt solid #CDEAF4; border-radius: 16pt; overflow: hidden;
  height: 392pt; text-align: center }
.products img { width: 100%; height: 300pt; object-fit: contain; padding-top: 12pt }
.products img.photo { object-fit: cover; object-position: 50% 45%; padding: 0; height: 300pt }
.products figcaption { padding: 10pt 8pt; display: flex; flex-direction: column; line-height: 1.4 }
.products b { font-size: 13pt; color: #063B5C } .products span { font-size: 10.5pt; color: #0796C7 }

.ribbon { display: flex; align-items: center; gap: 12pt; margin: 26pt 62pt 0 }
.ribbon span:last-child { background: #063B5C; color: #fff; font-weight: 700; padding: 8pt 26pt;
  border-radius: 0 22pt 22pt 0; font-size: 15pt }
.intro { margin: 18pt 66pt 0; font-size: 14.5pt; line-height: 1.7 }
h4 { text-align: center; margin: 22pt 0 14pt; color: #063B5C; letter-spacing: .12em; font-size: 14pt }
.extends { list-style: none; display: grid; grid-template-columns: 1fr 1fr; gap: 12pt 24pt; margin: 0 66pt }
.extends li { display: flex; align-items: center; gap: 12pt; background: #fff; border: 1pt solid #CDEAF4;
  border-radius: 30pt; padding: 7pt 12pt; font-weight: 600; font-size: 13pt }
.strip { position: absolute; left: 40pt; right: 40pt; bottom: 78pt; display: grid;
  grid-template-columns: repeat(3, 1fr); gap: 14pt }
.strip img { width: 100%; height: 390pt; border-radius: 12pt }

.gallery-title { font-size: 26pt; font-weight: 600; color: #063B5C; padding: 86pt 60pt 18pt }
.gallery { display: grid; grid-template-columns: 1fr 1fr; gap: 18pt; margin: 0 60pt }
.gallery img { width: 100%; height: 440pt; border-radius: 6pt }
.gallery.three img:first-child { grid-column: span 2; height: 420pt }
.gallery.three img { height: 460pt }

.truck { width: 440pt; height: 265pt; margin: 14pt auto 0; border-radius: 16pt; border: 1pt solid #CDEAF4 }
.call { display: flex; justify-content: center; align-items: center; gap: 16pt; margin-top: 20pt }
.call small { display: block; font-size: 12pt } .call b { font-size: 30pt; color: #063B5C }

.page.back { background: #063B5C; color: #fff }
.back-body { padding: 74pt 70pt 0 }
.back .wordmark { color: #fff }
.back h2 { font-size: 28pt; margin-top: 42pt; letter-spacing: .08em }
.contact { list-style: none; margin-top: 14pt }
.contact li { display: flex; align-items: center; gap: 16pt; padding: 14pt 0;
  border-bottom: 1pt dashed rgba(255,255,255,.35); font-size: 17pt }
.contact .badge { background: #0796C7 }
.back-bottles { position: absolute; left: 0; right: 0; bottom: 96pt; display: flex; justify-content: center;
  align-items: flex-end; gap: 4pt; z-index: 2 }
.back-bottles img { object-fit: contain; height: 420pt; width: 262pt }
.back-bottles img:nth-child(2) { height: 300pt; width: 170pt }
.back-bottles img:nth-child(3) { height: 230pt; width: 140pt }
.back-wave { bottom: 0; height: 170pt }
"""


def build():
    pages = [
        cover(),
        philosophy(),
        welcome(),
        story(),
        values(),
        process(),
        quality(),
        products(),
        home_service(),
        business_service(),
        full_picture(),
        gallery(
            "is purity you can see",
            (("blue-1.jpg", "50% 40%"), ("blue-2.jpg", "50% 40%"), ("blue-3.jpg", "50% 35%"),
             ("family.jpg", "50% 50%")),
        ),
        gallery(
            "is care in every label",
            (("duo.jpg", "50% 60%"), ("purple-shot.jpg", "50% 55%"), ("purple-1500.jpg", "50% 50%")),
            "three",
        ),
        how_it_works(),
        back(),
    ]
    fonts = (
        "https://fonts.googleapis.com/css2?family=Dancing+Script:wght@600&family=Inter:wght@400;600"
        "&family=Manrope:wght@600;700;800&display=block"
    )
    markup = (
        f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>AQUA SURE Company Profile</title>'
        f'<link rel="stylesheet" href="{fonts}"><style>{CSS}</style></head><body>{"".join(pages)}</body></html>'
    )
    browser = next(b for b in BROWSERS if Path(b).exists())
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        html = Path(profile) / "profile.html"
        html.write_text(markup, "utf-8")
        subprocess.run(
            [browser, "--headless", "--disable-gpu", f"--user-data-dir={profile}", "--no-pdf-header-footer",
             "--virtual-time-budget=10000", f"--print-to-pdf={OUT}", html.as_uri()],
            check=True,
            timeout=120,
            capture_output=True,
        )
    print(OUT, len(pages), "pages")


if __name__ == "__main__":
    build()
