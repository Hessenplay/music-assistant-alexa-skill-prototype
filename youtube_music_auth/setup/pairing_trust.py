"""Explicit, origin-bound trust for the managed device protocol only."""
import json
import re
import ssl
from pathlib import Path
from manager import validate_origin

def load_trust(path="/data/options.json"):
    try:
        options = json.loads(Path(path).read_text())
    except FileNotFoundError:
        return None
    origin = options.get("MA_PAIRING_ORIGIN", "")
    pem = options.get("MA_PAIRING_CA", "")
    if not origin and not pem:
        return None
    if not isinstance(origin, str) or not origin or validate_origin(origin) != origin:
        raise ValueError("Invalid pairing trust origin")
    if not isinstance(pem, str) or len(pem) > 8192 or not re.fullmatch(
            r"-----BEGIN CERTIFICATE-----\s+[A-Za-z0-9+/=\s]+-----END CERTIFICATE-----\s*", pem):
        raise ValueError("Exactly one public CA certificate is required")
    # Use only the expressly selected CA, not the global store, for this origin.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_verify_locations(cadata=pem)
    if context.cert_store_stats()["x509_ca"] != 1 or context.cert_store_stats()["x509"] != 1:
        raise ValueError("Pairing trust requires one CA certificate")
    return origin, context

def context_for(origin, trust):
    if trust is None:
        return ssl.create_default_context()
    expected, context = trust
    if origin != expected:
        raise ValueError("Pairing origin differs from configured trust")
    return context
