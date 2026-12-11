from django import template

register = template.Library()


@register.filter
def percent(value, digits=1):
    """0.9712 -> '97.1%'; None -> '–'."""
    if value is None or value == "":
        return "–"
    return f"{float(value) * 100:.{int(digits)}f}%"


@register.filter
def label_name(value):
    return {"with_mask": "Mask", "without_mask": "No mask"}.get(value, value)


@register.filter
def get_item(mapping, key):
    try:
        return mapping.get(key)
    except AttributeError:
        return None
