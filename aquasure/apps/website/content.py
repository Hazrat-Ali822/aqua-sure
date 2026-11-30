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
    # Which bottle illustration (an SVG symbol in website/_svg_defs.html) represents the product.
    art: str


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
        art="dispenser",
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
    Product(
        slug="1-5-litre",
        name="1.5 Litre Bottle",
        size_label="1.5 L",
        audience="Daily use and meetings",
        summary="A full-day bottle for the desk, the car, or the meeting room.",
        features=("Tamper-evident cap", "Supplied in cartons", "Office and retail supply"),
        returnable=False,
        art="bottle",
    ),
    Product(
        slug="500-ml",
        name="500 ml Bottle",
        size_label="500 ml",
        audience="On the go and events",
        summary="A personal bottle for travel, events, and hospitality.",
        features=("Tamper-evident cap", "Supplied in cartons", "Event and bulk orders"),
        returnable=False,
        art="small",
    ),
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
