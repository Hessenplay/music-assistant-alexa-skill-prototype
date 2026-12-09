"""Fail-closed helpers for the Alexa bridge."""
import hmac
import re
from pathlib import Path
import os

_SKILL_ID = re.compile(r"amzn1\.ask\.skill\.[0-9a-fA-F-]{36}")

def configured_skill_id():
    try:
        value = Path(os.environ.get("ALEXA_SKILL_ID_FILE", "/data/alexa_skill_id")).read_text().strip()
    except OSError:
        return ""
    return value if _SKILL_ID.fullmatch(value) else ""

def matches_skill(payload, expected):
    if not expected or not isinstance(payload, dict):
        return False
    try:
        ids = []
        context = payload.get("context", {})
        system = context.get("System", {})
        if "application" in system:
            ids.append(system["application"]["applicationId"])
        session = payload.get("session", {})
        if "application" in session:
            ids.append(session["application"]["applicationId"])
        return bool(ids) and all(isinstance(value, str) and hmac.compare_digest(value.encode(), expected.encode()) for value in ids)
    except (AttributeError, KeyError, TypeError):
        return False

def credentials_match(actual_user, actual_password, expected_user, expected_password):
    if not expected_user or not expected_password or actual_user is None or actual_password is None:
        return False
    return hmac.compare_digest(str(actual_user).encode(), expected_user.encode()) & hmac.compare_digest(str(actual_password).encode(), expected_password.encode())

def trusted_ingress(environ):
    return environ.get("REMOTE_ADDR") == "172.30.32.2" and environ.get("HTTP_X_INGRESS_PATH", "").startswith("/api/hassio_ingress/")


def redact_diagnostics(value):
    """Keep useful request types and device IDs but never store access capabilities."""
    if isinstance(value, dict):
        hidden = {"apiaccesstoken", "accesstoken", "refreshtoken", "token",
                  "authorization", "password", "streamurl", "url", "userId".lower(),
                  "sessionid", "audiosources", "backgroundimagesource", "coverimagesource", "imageurl"}
        return {key: ("[redacted]" if str(key).lower() in hidden else redact_diagnostics(item))
                for key, item in value.items()}
    if isinstance(value, list):
        return [redact_diagnostics(item) for item in value]
    if isinstance(value, str) and ("_ma_bridge_sig=" in value or "_ma_bridge_exp=" in value):
        return "[redacted stream capability]"
    return value
