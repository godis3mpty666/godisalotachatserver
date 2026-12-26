"""Web-Push ohne Inhalt: weckt nur den Service Worker auf dem Handy. Der Text steht dort, hier geht nichts ueber das Video raus.

Der Schluessel (VAPID, nur fuer diese Hinweise) liegt in der Datendatei mit Rechten 0600. Signiert wird mit openssl,
weil das Python-Paket cryptography hier nicht installiert ist.
"""
from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

# Nur die Dienste der Browserhersteller, damit der Server nicht zu beliebigen Adressen geschickt werden kann
HOSTS = re.compile(r"fcm\.googleapis\.com|updates\.push\.services\.mozilla\.com|(?:[a-z0-9-]+\.)+push\.apple\.com|(?:[a-z0-9-]+\.)+notify\.windows\.com")
TTL = 4 * 3600


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


_open = urllib.request.build_opener(_NoRedirect).open


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _ssl(*args: str, data: bytes = b"") -> bytes:
    res = subprocess.run(["openssl", *args], input=data, capture_output=True, timeout=15)
    if res.returncode:
        raise OSError("openssl konnte den Hinweis-Schlüssel nicht verwenden")
    return res.stdout


def public_key(pem: Path) -> str:
    """Oeffentlicher Teil fuer den Browser; legt den Schluessel beim ersten Mal an."""
    if not pem.exists():
        raw = _ssl("ecparam", "-name", "prime256v1", "-genkey", "-noout")
        tmp = pem.with_suffix(".tmp")
        tmp.unlink(missing_ok=True)
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as fh:
            fh.write(raw)
        tmp.replace(pem)
    return _b64(_ssl("ec", "-in", str(pem), "-pubout", "-outform", "DER")[-65:])


def _raw_signature(der: bytes) -> bytes:
    out, pos = b"", 2
    for _ in range(2):
        size = der[pos + 1]
        out += int.from_bytes(der[pos + 2:pos + 2 + size], "big").to_bytes(32, "big")
        pos += 2 + size
    return out


def valid(endpoint: str) -> bool:
    try:
        url = urllib.parse.urlsplit(endpoint)
        return len(endpoint) < 1000 and url.scheme == "https" and url.port in {None, 443} and not url.username and bool(HOSTS.fullmatch(url.hostname or ""))
    except ValueError:
        return False


def send(pem: Path, endpoint: str) -> bool:
    """True = angenommen, False = Handy ist dort abgemeldet. Andere Fehler als OSError."""
    if not valid(endpoint):
        return False
    url = urllib.parse.urlsplit(endpoint)
    claims = {"aud": f"{url.scheme}://{url.netloc}", "exp": int(time.time()) + 12 * 3600, "sub": "https://example.com"}  # bewusst ohne Angaben zum Benutzer
    head = ".".join(_b64(json.dumps(x, separators=(",", ":")).encode()) for x in ({"typ": "JWT", "alg": "ES256"}, claims))
    key = public_key(pem)
    token = head + "." + _b64(_raw_signature(_ssl("dgst", "-sha256", "-sign", str(pem), data=head.encode())))
    req = urllib.request.Request(endpoint, data=b"", method="POST", headers={"TTL": str(TTL), "Urgency": "high", "Content-Length": "0", "User-Agent": "webpush",
                                                                             "Authorization": f"vapid t={token}, k={key}"})
    try:
        with _open(req, timeout=20):
            return True
    except urllib.error.HTTPError as exc:
        if exc.code in {404, 410}:
            return False
        raise OSError(f"Hinweis-Dienst antwortet mit {exc.code}") from None
