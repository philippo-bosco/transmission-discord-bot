import re
from base64 import b32decode
from urllib.parse import parse_qsl

from utils.rpc import HASH, MAGNET_PREFIX

MAX_URL_LENGTH = 6000
BASE32_HASH = re.compile(r"[A-Za-z2-7]{32}")
V2_TOPIC = re.compile(r"urn:btmh:1220[0-9a-f]{64}", re.ASCII | re.IGNORECASE)


def normalize_magnet(value: object) -> str | None:
    """Rebuild a tracker-free magnet from a bare hex hash or one v1 exact topic."""
    if not isinstance(value, str) or not 1 <= len(value) <= MAX_URL_LENGTH:
        return None
    if HASH.fullmatch(value):
        return MAGNET_PREFIX + value.lower()

    # Require the exact URI form without an authority, path or fragment. Split
    # fields before percent decoding so escaped '&' cannot introduce an xt.
    scheme, _, query = value.partition("?")
    if scheme.lower() != "magnet:" or not query or "#" in query:
        return None
    # parse_qsl leaves broken percent escapes untouched even in strict mode.
    if re.search(r"%(?![0-9a-fA-F]{2})", query):
        return None
    try:
        fields = parse_qsl(
            query, keep_blank_values=True, strict_parsing=True, errors="strict"
        )
    except ValueError:
        return None

    info_hash = None
    has_v2 = False
    for key, field in fields:
        if not re.fullmatch(r"[a-zA-Z0-9._~-]+", key) or not field.isprintable():
            return None
        if key.lower() != "xt":
            continue
        # BEP 9 allows a hybrid magnet. Only the v1 topic goes to Transmission.
        if not has_v2 and V2_TOPIC.fullmatch(field):
            has_v2 = True
            continue
        urn, _, digest = field.rpartition(":")
        if info_hash is not None or urn.lower() != "urn:btih":
            return None
        if HASH.fullmatch(digest):
            info_hash = digest.lower()
        elif BASE32_HASH.fullmatch(digest):
            info_hash = b32decode(digest, casefold=True).hex()
        else:
            return None

    return MAGNET_PREFIX + info_hash if info_hash else None
