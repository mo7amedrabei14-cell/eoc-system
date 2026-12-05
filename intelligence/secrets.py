"""Secret handling for source credentials.

Only refresh tokens and similar secrets are encrypted. The key comes from
``INTELLIGENCE_ENCRYPTION_KEY``; without it the engine refuses to store secrets
rather than writing them in clear text.

Ciphertext format
-----------------
``v2:<fernet token>``. The version prefix lets a key be rotated without losing
existing connections: ``INTELLIGENCE_ENCRYPTION_KEY_PREVIOUS`` is tried when the
current key cannot decrypt. Blobs written before the prefix existed (plain
Fernet tokens) are still readable and are transparently re-encrypted the next
time the secret is saved.
"""

from __future__ import annotations

import base64
import hashlib

from intelligence.errors import ConfigurationError
from intelligence.settings import get_settings

_PREFIX = "v2:"


def _fernet(key_material: str):
    try:
        from cryptography.fernet import Fernet
    except Exception as exc:  # pragma: no cover - depends on the environment
        raise ConfigurationError(
            "The 'cryptography' package is required to store source secrets.",
            detail=str(exc),
        ) from exc
    derived = base64.urlsafe_b64encode(hashlib.sha256(key_material.encode("utf-8")).digest())
    return Fernet(derived)


def key_fingerprint() -> str:
    material = get_settings().encryption_key
    if not material:
        return ""
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:12]


def encrypt_secret(value: str) -> str:
    settings = get_settings()
    if not settings.encryption_key:
        raise ConfigurationError(
            "INTELLIGENCE_ENCRYPTION_KEY is not configured; refusing to store a secret."
        )
    if not value:
        raise ConfigurationError("empty secret")
    token = _fernet(settings.encryption_key).encrypt(value.encode("utf-8")).decode("ascii")
    return _PREFIX + token


def decrypt_secret(blob: str) -> str:
    settings = get_settings()
    if not settings.encryption_key:
        raise ConfigurationError(
            "INTELLIGENCE_ENCRYPTION_KEY is not configured; cannot read the stored secret."
        )
    if not blob:
        raise ConfigurationError("empty secret blob")

    body = blob[len(_PREFIX):] if blob.startswith(_PREFIX) else blob
    # Current key first, then the rotation key. A legacy (unprefixed) blob is
    # still handled by the same loop, so no migration step is required.
    candidates = [settings.encryption_key, settings.encryption_key_previous]
    for material in candidates:
        if not material:
            continue
        try:
            return _fernet(material).decrypt(body.encode("ascii")).decode("utf-8")
        except Exception:  # noqa: BLE001 - InvalidToken and friends: try next key
            continue

    raise ConfigurationError(
        "Stored secret could not be decrypted with the configured key "
        "(the key may have changed; reconnect the source to store a fresh secret)."
    )
