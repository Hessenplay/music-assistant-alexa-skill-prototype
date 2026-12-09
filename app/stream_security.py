"""Signed, expiring capabilities for an exact MA path and query.

Only read-only routes explicitly used by Music Assistant are allowed.
"""
import hashlib
import hmac
import re
import time
from urllib.parse import parse_qsl, quote, urlencode

ALLOWED = frozenset(("flow", "single", "ugp", "pluginsource", "source", "announcement", "imageproxy"))
TTL = 86400
EXP = "_ma_bridge_exp"
SIG = "_ma_bridge_sig"

def valid_secret(secret):
    return isinstance(secret, str) and re.fullmatch(r"[a-f0-9]{64}", secret) is not None

def canonical_path(path):
    if not isinstance(path, str) or "%" in path or "\\" in path or any(ord(c) < 32 or ord(c) == 127 for c in path):
        raise ValueError("Invalid path")
    parts = path.strip("/").split("/")
    if len(parts) < 2 or parts[0] not in ALLOWED or any(p in ("", ".", "..") for p in parts):
        raise ValueError("Unsupported stream path")
    if parts[0] == "ugp" and (len(parts) != 2 or not re.fullmatch(r"ugp_[a-zA-Z0-9_-]+\.(?:mp3|flac)", parts[1])):
        raise ValueError("Invalid universal group stream path")
    return "/" + "/".join(quote(p, safe="") for p in parts)

def _mac(secret, path, pairs, expires):
    if not valid_secret(secret):
        raise ValueError("Invalid bridge secret")
    material = f"{path}\n{urlencode(pairs)}\n{expires}".encode()
    return hmac.new(bytes.fromhex(secret), material, hashlib.sha256).hexdigest()

def sign(secret, decoded_path, query, now=None):
    path = canonical_path(decoded_path)
    pairs = [(k, v) for k, v in parse_qsl(query, keep_blank_values=True, max_num_fields=100) if k not in (EXP, SIG)]
    expires = str(int(time.time() if now is None else now) + TTL)
    return path, urlencode(pairs + [(EXP, expires), (SIG, _mac(secret, path, pairs, expires))])

def verify(secret, decoded_path, query, now=None):
    try:
        path = canonical_path(decoded_path)
        pairs = parse_qsl(query, keep_blank_values=True, max_num_fields=102)
        expiries = [v for k, v in pairs if k == EXP]
        signatures = [v for k, v in pairs if k == SIG]
        if len(expiries) != 1 or len(signatures) != 1:
            return None
        expiry, signature = expiries[0], signatures[0]
        if not re.fullmatch(r"[0-9]{1,12}", expiry) or not re.fullmatch(r"[a-f0-9]{64}", signature):
            return None
        current = int(time.time() if now is None else now)
        if not current <= int(expiry) <= current + TTL:
            return None
        upstream_pairs = [(k, v) for k, v in pairs if k not in (EXP, SIG)]
        if not hmac.compare_digest(signature, _mac(secret, path, upstream_pairs, expiry)):
            return None
        return path, urlencode(upstream_pairs)
    except (ValueError, TypeError, UnicodeError):
        return None
