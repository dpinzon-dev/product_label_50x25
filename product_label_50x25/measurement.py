"""Formatting and legacy parsing for the quantity printed on a label."""
import re
from decimal import Decimal

MEASUREMENT_UNITS = [
    ("g", "Gramos (g)"), ("kg", "Kilogramos (kg)"),
    ("mg", "Miligramos (mg)"), ("ml", "Mililitros (ml)"),
    ("l", "Litros (l)"), ("cl", "Centilitros (cl)"),
    ("oz", "Onzas (oz)"), ("lb", "Libras (lb)"),
    ("ud", "Unidades (ud)"), ("custom", "Otra unidad"),
]
MEASUREMENT_FIELDS = (
    "measurement_quantity", "measurement_unit", "measurement_approximate",
    "measurement_custom_unit",
)
DEFAULT_MEASUREMENT = {
    "measurement_quantity": False, "measurement_unit": "g",
    "measurement_approximate": True, "measurement_custom_unit": False,
}
_UNIT_ALIASES = {
    "g": "g", "gr": "g", "grs": "g", "gramo": "g", "gramos": "g",
    "kg": "kg", "kilo": "kg", "kilos": "kg", "kilogramos": "kg",
    "mg": "mg", "miligramo": "mg", "miligramos": "mg",
    "ml": "ml", "mililitro": "ml", "mililitros": "ml",
    "l": "l", "lt": "l", "litro": "l", "litros": "l",
    "cl": "cl", "centilitros": "cl", "oz": "oz", "onzas": "oz",
    "lb": "lb", "libras": "lb", "ud": "ud", "uds": "ud", "unidades": "ud",
}


def format_measurement(quantity, unit="g", approximate=True, custom_unit=False):
    quantity = "" if quantity is None or quantity is False else str(quantity).strip()
    if not quantity:
        return False
    if not re.fullmatch(r"[0-9]+(?:[.,][0-9]+)?", quantity) or Decimal(quantity.replace(",", ".")) <= 0:
        raise ValueError("La cantidad debe ser un número mayor que cero, por ejemplo 125 o 125,5.")
    if unit not in dict(MEASUREMENT_UNITS):
        raise ValueError("Seleccione una unidad de medida válida.")
    suffix = (custom_unit or "").strip() if unit == "custom" else unit
    text = " ".join(part for part in (quantity, suffix) if part)
    return text + (" aprox." if approximate else "")


def parse_measurement(text):
    """Unknown free text is preserved by callers; never guess its quantity."""
    text = (text or "").strip()
    if not text:
        return dict(DEFAULT_MEASUREMENT)
    approximate = re.search(
        r"(?:aprox\.?|aproximadamente|aproximados?|aproximadas?)$", text, re.IGNORECASE,
    )
    if approximate:
        text = text[:approximate.start()].strip()
    match = re.fullmatch(r"([0-9]+(?:[.,][0-9]+)?)\s*([a-zA-Z]+)?", text)
    if not match:
        return None
    quantity, unit_text = match.groups()
    unit_text = unit_text or "g"
    unit = _UNIT_ALIASES.get(unit_text.lower(), "custom")
    try:
        format_measurement(quantity, unit, bool(approximate), unit_text)
    except ValueError:
        return None
    return {
        "measurement_quantity": quantity, "measurement_unit": unit,
        "measurement_approximate": bool(approximate),
        "measurement_custom_unit": unit_text if unit == "custom" else False,
    }


def prepare_measurement_values(values, current=None):
    """Normalize explicit structured edits, leaving legacy strings intact."""
    values = dict(values)
    if set(MEASUREMENT_FIELDS).intersection(values) and values.get("measurement_configured", True):
        measurement = {**DEFAULT_MEASUREMENT, **(current or {})}
        measurement.update({key: values[key] for key in MEASUREMENT_FIELDS if key in values})
        quantity = measurement["measurement_quantity"]
        measurement["measurement_quantity"] = (
            str(quantity).strip() if quantity is not None and quantity is not False else False
        ) or False
        measurement["measurement_custom_unit"] = (measurement["measurement_custom_unit"] or "").strip() or False
        values.update(measurement)
        values["measurement_configured"] = True
        values["approx_weight"] = format_measurement(
            measurement["measurement_quantity"], measurement["measurement_unit"],
            measurement["measurement_approximate"], measurement["measurement_custom_unit"],
        )
    elif "approx_weight" in values and not set(MEASUREMENT_FIELDS).intersection(values):
        values.update(parse_measurement(values["approx_weight"]) or DEFAULT_MEASUREMENT)
        values["measurement_configured"] = False
    return values
