"""Auth PKI by-signature per la CLI — port Python del flusso clodia-web/PWA.

L'owner fornisce la masterkey (recovery, pkcs8 base64). Firmiamo un session token
`ckt1`; `/clodia/whoami` identifica il principal dalla firma (la chiave pubblica
derivata dalla masterkey è confrontata coi cert emessi dalla CA dell'istanza).
La masterkey NON lascia mai la macchina: si firma solo localmente.
"""
from __future__ import annotations

import base64
import json
import re
import time

from cryptography.hazmat.primitives.serialization import load_der_private_key

PREFIX = "ckt1"
AUD = "keystore"
DEFAULT_TTL = 12 * 3600
_INVIS = re.compile(r"[\s ​‌‍﻿]+")


def _b64url(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _extract_key_b64(text: str) -> str:
    """Ripulisce la masterkey incollata: scarta header PEM e righe non-base64,
    tollerante a spazi/invisibili (come l'estrattore della webui)."""
    lines = []
    for ln in text.splitlines():
        ln = _INVIS.sub("", ln)
        if ln and not ln.startswith("-----") and re.fullmatch(r"[A-Za-z0-9+/_=-]+", ln):
            lines.append(ln)
    joined = "".join(lines)
    if joined:
        return joined
    return re.sub(r"[^A-Za-z0-9+/_=-]", "", _INVIS.sub("", text))


def _bytes_from_b64(b64: str) -> bytes:
    clean = b64.strip().replace("-", "+").replace("_", "/")
    pad = clean + "=" * ((4 - len(clean) % 4) % 4)
    return base64.b64decode(pad)


def sign_token(principal: str, recovery_b64: str, ttl: int = DEFAULT_TTL) -> tuple[str, int]:
    """Firma un session token ckt1 con la masterkey. `principal=''` per il probe
    iniziale (whoami identifica chi sei dalla firma)."""
    pkcs8 = _bytes_from_b64(_extract_key_b64(recovery_b64))
    key = load_der_private_key(pkcs8, password=None)
    now = int(time.time())
    exp = now + ttl
    payload = {"agent": principal, "execution_id": "", "iat": now, "exp": exp, "aud": AUD}
    body = _b64url(json.dumps(payload, separators=(",", ":")).encode())
    sig = key.sign(body.encode())
    return f"{PREFIX}.{body}.{_b64url(sig)}", exp
