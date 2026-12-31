"""Editable marketing content for the public website.

Facts marked "confirm" in findings.md (product range, process steps) must be approved by
the owner before go-live.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Product:
    slug: str
    name: str
    size_label: str
    audience: str
    summary: str
    features: tuple[str, ...]
    returnable: bool
    # A product shows its photo (a static file path) or, without one, a bottle illustration
    # (an SVG symbol in website/_svg_defs.html).
    art: str = ""
    photo: str = ""
    # Price of one bottle in whole rupees, set by the owner for the website. It is not read
    # from the ERP price list. None means no price is shown.
    price: int | None = None


def _small_bottle(colour: str, price: int) -> Product:
    return Product(
        slug=f"500-ml-{colour.lower()}",
        name=f"500 ml Bottle, {colour} Label",
        size_label="500 ml",
        audience="On the go and events",
        summary="A personal bottle for travel, events, and hospitality.",
        features=("Tamper-evident cap", "Supplied in cartons", "Event and bulk orders"),
        returnable=False,
        photo=f"img/products/{colour.lower()}-500ml.webp",
        price=price,
    )


def _large_bottle(colour: str, price: int) -> Product:
    return Product(
        slug=f"1-5-litre-{colour.lower()}",
        name=f"1.5 Litre Bottle, {colour} Label",
        size_label="1.5 L",
        audience="Daily use and meetings",
        summary="A full-day bottle for the desk, the car, or the meeting room.",
        features=("Tamper-evident cap", "Supplied in cartons", "Office and retail supply"),
        returnable=False,
        photo=f"img/products/{colour.lower()}-1500ml.webp",
        price=price,
    )


PRODUCTS: tuple[Product, ...] = (
    Product(
        slug="19-litre",
        name="19 Litre Dispenser Bottle",
        size_label="19 L",
        audience="Homes and offices",
        summary="Our returnable dispenser bottle, delivered full and collected empty on your schedule.",
        features=(
            "Fits standard water dispensers",
            "Returnable bottle exchange",
            "Scheduled route delivery",
        ),
        returnable=True,
        photo="img/products/19-litre.webp",
    ),
    Product(
        slug="6-litre",
        name="6 Litre Family Bottle",
        size_label="6 L",
        audience="Kitchens and small households",
        summary="A convenient size for everyday cooking and drinking at home.",
        features=("Easy-grip handle", "Sealed for freshness", "Ideal for kitchen use"),
        returnable=False,
        art="jug",
    ),
    _large_bottle("Blue", 35),
    _large_bottle("Purple", 55),
    _small_bottle("Blue", 20),
    _small_bottle("Purple", 30),
)


@dataclass(frozen=True)
class ProcessStep:
    title: str
    text: str


PROCESS_STEPS: tuple[ProcessStep, ...] = (
    ProcessStep(
        "Source water intake", "Water enters the plant through a controlled intake and is pre-filtered."
    ),
    ProcessStep(
        "Multi-stage filtration", "Sediment and carbon stages remove particles, odour, and impurities."
    ),
    ProcessStep("Purification", "Purification and disinfection stages prepare the water for bottling."),
    ProcessStep("Quality checks", "Every production batch is checked and recorded before it is released."),
    ProcessStep("Hygienic bottling", "Bottles are cleaned, filled, and sealed in a controlled filling area."),
    ProcessStep(
        "Sealed delivery", "Sealed bottles go to our warehouse and out on scheduled delivery routes."
    ),
)
