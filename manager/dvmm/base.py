"""Small things every part of the app shares."""
import os, re
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class UserError(Exception):
    """Shown to the person as is."""


def both(n, width=1):
    """An ID in decimal and hex, always in this order."""
    return '%d dec (%0*X hex)' % (n, width, n)


def _int(v, lo, hi, name):
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        raise UserError('%s must be a whole number from %d to %d.' % (name, lo, hi))
    return v


def _text(v, name, rx=r"[^\",\\\x00-\x1f]{0,64}"):
    v = str(v or '').strip()
    if not re.fullmatch(rx, v):
        raise UserError('%s has characters that are not allowed.' % name)
    return v
