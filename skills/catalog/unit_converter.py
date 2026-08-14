"""
skills/catalog/unit_converter.py — Unit Conversion Skill

Converts between common units across length, weight, temperature, volume, speed, etc.
"""

SKILL_META = {
    "name": "unit_converter",
    "description": "Convert between units of length, weight, temperature, volume, speed, and more",
    "version": "1.0.0",
    "author": "ROSE",
    "tags": ["convert", "units", "measurement", "utility"],
}

# Conversion tables: all values are multipliers to base SI unit
_LENGTH = {  # base: meter
    "m": 1, "meter": 1, "meters": 1,
    "km": 1000, "kilometer": 1000, "kilometers": 1000,
    "cm": 0.01, "centimeter": 0.01, "centimeters": 0.01,
    "mm": 0.001, "millimeter": 0.001, "millimeters": 0.001,
    "mi": 1609.344, "mile": 1609.344, "miles": 1609.344,
    "ft": 0.3048, "foot": 0.3048, "feet": 0.3048,
    "in": 0.0254, "inch": 0.0254, "inches": 0.0254,
    "yd": 0.9144, "yard": 0.9144, "yards": 0.9144,
    "nm": 1852, "nautical mile": 1852,
}
_WEIGHT = {  # base: kilogram
    "kg": 1, "kilogram": 1, "kilograms": 1,
    "g": 0.001, "gram": 0.001, "grams": 0.001,
    "mg": 1e-6, "milligram": 1e-6, "milligrams": 1e-6,
    "lb": 0.453592, "pound": 0.453592, "pounds": 0.453592,
    "oz": 0.0283495, "ounce": 0.0283495, "ounces": 0.0283495,
    "t": 1000, "tonne": 1000, "ton": 907.185, "tons": 907.185,
}
_VOLUME = {  # base: liter
    "l": 1, "liter": 1, "liters": 1, "litre": 1, "litres": 1,
    "ml": 0.001, "milliliter": 0.001, "milliliters": 0.001,
    "m3": 1000, "cubic meter": 1000,
    "gal": 3.78541, "gallon": 3.78541, "gallons": 3.78541,
    "qt": 0.946353, "quart": 0.946353, "quarts": 0.946353,
    "pt": 0.473176, "pint": 0.473176, "pints": 0.473176,
    "fl oz": 0.0295735, "fluid ounce": 0.0295735,
    "cup": 0.236588, "cups": 0.236588,
    "tbsp": 0.0147868, "tablespoon": 0.0147868,
    "tsp": 0.00492892, "teaspoon": 0.00492892,
}
_SPEED = {  # base: m/s
    "m/s": 1, "mps": 1,
    "km/h": 1/3.6, "kph": 1/3.6, "kmh": 1/3.6,
    "mph": 0.44704, "mi/h": 0.44704,
    "knot": 0.514444, "knots": 0.514444,
    "ft/s": 0.3048,
}
_AREA = {  # base: m²
    "m2": 1, "sqm": 1, "square meter": 1,
    "km2": 1e6, "square kilometer": 1e6,
    "cm2": 1e-4, "square centimeter": 1e-4,
    "ha": 10000, "hectare": 10000, "hectares": 10000,
    "acre": 4046.86, "acres": 4046.86,
    "sqft": 0.092903, "square foot": 0.092903, "square feet": 0.092903,
    "sqmi": 2589988.11, "square mile": 2589988.11,
    "sqyd": 0.836127, "square yard": 0.836127,
}
_DATA = {  # base: byte
    "b": 1, "byte": 1, "bytes": 1,
    "kb": 1024, "kilobyte": 1024, "kilobytes": 1024,
    "mb": 1048576, "megabyte": 1048576, "megabytes": 1048576,
    "gb": 1073741824, "gigabyte": 1073741824, "gigabytes": 1073741824,
    "tb": 1099511627776, "terabyte": 1099511627776, "terabytes": 1099511627776,
    "kib": 1024, "mib": 1048576, "gib": 1073741824, "tib": 1099511627776,
}

_TABLES = [_LENGTH, _WEIGHT, _VOLUME, _SPEED, _AREA, _DATA]

_CATEGORY_NAMES = {
    id(_LENGTH): "length", id(_WEIGHT): "weight", id(_VOLUME): "volume",
    id(_SPEED): "speed", id(_AREA): "area", id(_DATA): "data storage",
}


def _find_unit(unit_str: str):
    """Return (value_in_base, table) or (None, None)."""
    u = unit_str.lower().strip()
    for table in _TABLES:
        if u in table:
            return table[u], table
    return None, None


def _format_num(v: float) -> str:
    if v == int(v) and abs(v) < 1e12:
        return str(int(v))
    return f"{v:.6g}"


def run(value: float | str, from_unit: str, to_unit: str) -> str:
    """
    Convert a value from one unit to another.

    Args:
        value: Numeric value to convert
        from_unit: Source unit (e.g. "km", "lbs", "celsius")
        to_unit: Target unit (e.g. "miles", "kg", "fahrenheit")

    Returns:
        Conversion result as a formatted string
    """
    try:
        value = float(value)
    except (TypeError, ValueError):
        return f"Invalid value: '{value}'"

    from_u = from_unit.lower().strip()
    to_u   = to_unit.lower().strip()

    # Temperature is special (not multiplicative)
    temp_units = {"c", "celsius", "f", "fahrenheit", "k", "kelvin"}
    if from_u in temp_units or to_u in temp_units:
        return _convert_temp(value, from_u, to_u)

    from_factor, from_table = _find_unit(from_u)
    to_factor,   to_table   = _find_unit(to_u)

    if from_factor is None:
        return f"Unknown unit: '{from_unit}'"
    if to_factor is None:
        return f"Unknown unit: '{to_unit}'"
    if from_table is not to_table:
        cat1 = _CATEGORY_NAMES.get(id(from_table), "?")
        cat2 = _CATEGORY_NAMES.get(id(to_table), "?")
        return f"Cannot convert {cat1} → {cat2}"

    result = value * from_factor / to_factor
    return f"🔄 {_format_num(value)} {from_unit} = {_format_num(result)} {to_unit}"


def _convert_temp(value: float, from_u: str, to_u: str) -> str:
    # Convert to Celsius first
    if from_u in ("c", "celsius"):
        celsius = value
    elif from_u in ("f", "fahrenheit"):
        celsius = (value - 32) * 5 / 9
    elif from_u in ("k", "kelvin"):
        celsius = value - 273.15
    else:
        return f"Unknown temperature unit: '{from_u}'"

    # Convert from Celsius to target
    if to_u in ("c", "celsius"):
        result = celsius
    elif to_u in ("f", "fahrenheit"):
        result = celsius * 9 / 5 + 32
    elif to_u in ("k", "kelvin"):
        result = celsius + 273.15
    else:
        return f"Unknown temperature unit: '{to_u}'"

    return f"🌡️ {_format_num(value)} {from_u} = {_format_num(result)} {to_u}"
