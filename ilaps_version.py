"""Version of this Ilaps fork (Virginia Tech Department of Geosciences LA-ICP-MS lab).

Raise __version__ with every change. Raise REQUIRED_IMGMS to the imgMS version this code needs
(imgMS/__init__.py in the imgMS-vt fork); Ilaps warns at start-up when the installed imgMS is older.
"""
__version__ = '1.0'
REQUIRED_IMGMS = '0.3.0'


def version_tuple(text):
    """'0.3.1' -> (0, 3, 1); non-numeric parts (e.g. '0.3.1+local') are ignored."""
    parts = []
    for p in str(text).split('+')[0].split('.'):
        digits = ''.join(c for c in p if c.isdigit())
        if not digits:
            break
        parts.append(int(digits))
    return tuple(parts)


def imgms_version():
    """Installed imgMS version ('0.2.12' for versions before the fork numbered its releases)."""
    try:
        import imgMS
        return getattr(imgMS, '__version__', None) or __import__('importlib.metadata').metadata.version('imgMS')
    except Exception:
        return 'unknown'


def imgms_outdated():
    v = imgms_version()
    return v == 'unknown' or version_tuple(v) < version_tuple(REQUIRED_IMGMS)
