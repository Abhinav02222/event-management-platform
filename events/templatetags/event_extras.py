from django import template

register = template.Library()


@register.filter
def split_items(text):
    """'a | b | c' per line -> [['a','b','c'], ...]"""
    rows = []
    for line in (text or "").splitlines():
        if line.strip():
            rows.append([part.strip() for part in line.split("|")])
    return rows


@register.filter
def lines(text):
    return [line.strip() for line in (text or "").splitlines() if line.strip()]


@register.filter
def safe_url(value):
    """Only allow http(s) links so organizers cannot inject javascript: URLs."""
    value = (value or "").strip()
    return value if value.lower().startswith(("http://", "https://")) else ""
