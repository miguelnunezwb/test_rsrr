"""Compute short hash fingerprints for prompt text.

Use :func:`fingerprint` to hash rendered prompt text for logging and caching.
"""

from __future__ import annotations

import hashlib


def fingerprint(text: str, length: int = 16) -> str:
    """Return a short SHA-256 hex prefix for a text string.

    Takes ``text`` as the string to hash.
    Takes optional ``length`` as the number of hex characters to keep.
    Default is 16.
    Returns the first ``length`` characters of the SHA-256 hash.
    """
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:length]
