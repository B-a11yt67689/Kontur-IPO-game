"""Product metric tracks from Holst table 18d9c717-6f28-44ac-a6f2-e3ed6d483ff1."""

from decimal import Decimal

_TRACKS = {
    code: tuple(Decimal(value) for value in row.split())
    for code, row in {
        "orders_per_client": (
            "1.2 1.3 1.4 1.5 1.6 1.65 1.7 1.75 1.8 1.85 "
            "1.9 1.95 2.0 2.05 2.1 2.15 2.2 2.25 2.3 2.35"
        ),
        "average_price": (
            "1.9 1.95 2.0 2.05 2.1 2.15 2.2 2.25 2.3 2.35 "
            "2.4 2.45 2.5 2.55 2.6 2.65 2.7 2.75 2.8 2.85"
        ),
        "payment_conversion": (
            "0.06 0.065 0.07 0.075 0.08 0.085 0.09 0.095 0.1 0.105 "
            "0.11 0.115 0.12 0.125 0.13 0.135 0.14 0.145 0.15 0.155"
        ),
        "retention": (
            "0.3 0.33 0.36 0.39 0.42 0.45 0.47 0.49 0.51 0.53 "
            "0.55 0.57 0.59 0.61 0.64 0.67 0.7 0.73 0.75 0.77"
        ),
        "virality": (
            "0.06 0.09 0.12 0.15 0.18 0.21 0.23 0.25 0.27 0.29 "
            "0.31 0.33 0.35 0.37 0.39 0.41 0.43 0.45 0.47 0.49"
        ),
    }.items()
}

METRIC_CODES = frozenset(_TRACKS)


def get_metric_value(code: str, position: int) -> Decimal:
    """Look up a product metric at a position from 1 to 20 inclusive."""
    if not isinstance(code, str):
        raise TypeError("code must be a string")
    if code not in _TRACKS:
        raise ValueError(f"unknown metric code: {code!r}")
    if not isinstance(position, int) or isinstance(position, bool):
        raise TypeError("position must be an int")
    track = _TRACKS[code]
    if not 1 <= position <= len(track):
        raise ValueError(f"position must be between 1 and {len(track)}")
    return track[position - 1]
