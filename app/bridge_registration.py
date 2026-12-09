"""Recover Nabu Casa registration after HA or Cloud is unavailable at startup.

Only the authenticated local Supervisor endpoint can supply the public origin.
No credentials are sent to the public endpoint or to redirects.
"""
import json
import logging
import os
import re
import secrets
import socket
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, HTTPRedirectHandler, build_opener

from stream_security import valid_secret, verify

DOMAIN = "music_assistant_alexa_skill"
PREFIX = "/api/" + DOMAIN
REGISTER_URL = "http://supervisor/core/api/" + DOMAIN + "/register"
_lock = threading.Lock()
_last_attempt = -1000.0
_LOGGER = logging.getLogger(__name__)


def valid_origin(url, suffix="/stream"):
    try:
        p = urlsplit(url)
        return (p.scheme == "https" and p.port in (None, 443)
                and p.username is None and p.password is None
                and re.fullmatch(r"[a-z0-9-]+\.ui\.nabu\.casa", p.hostname or "")
                and p.path == PREFIX + suffix
                and not p.query and not p.fragment)
    except (TypeError, ValueError):
        return False


def stream_secret():
    path = Path("/data/ma_bridge_secret")
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        pass
    else:
        with os.fdopen(fd, "w") as handle:
            handle.write(secrets.token_hex(32) + "\n")
    secret = path.read_text().strip()
    if not valid_secret(secret):
        raise ValueError("Invalid bridge secret")
    return secret


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def refresh_registration():
    global _last_attempt
    with _lock:
        current = (os.environ.get("MA_HOSTNAME") or "").rstrip("/")
        if valid_origin(current):
            return current
        now = time.monotonic()
        if now - _last_attempt < 15:
            return ""
        _last_attempt = now
        token = os.environ.get("SUPERVISOR_TOKEN", "").strip()
        if not token:
            return ""
        try:
            body = json.dumps({
                "addon_base_url": "http://" + socket.gethostname() + ":5000",
                "stream_signing_secret": stream_secret(),
            }).encode()
            request = Request(REGISTER_URL, data=body, method="POST",
                              headers={"Authorization": "Bearer " + token,
                                       "Content-Type": "application/json"})
            with build_opener(_NoRedirect()).open(request, timeout=3) as response:
                result = json.loads(response.read(65536))
            stream = result.get("remote_stream_url", "")
            skill = result.get("skill_url", "")
            if not valid_origin(stream) or not valid_origin(skill, ""):
                return ""
            if urlsplit(stream).netloc != urlsplit(skill).netloc:
                return ""
            os.environ["MA_HOSTNAME"] = stream
            os.environ["SKILL_HOSTNAME"] = skill
            _LOGGER.info("Nabu Casa registration recovered")
            return stream
        except (OSError, ValueError, TypeError, AttributeError) as err:
            _LOGGER.warning("Nabu Casa registration not ready: %s", type(err).__name__)
            return ""


def get_stream_origin():
    current = (os.environ.get("MA_HOSTNAME") or "").rstrip("/")
    return current if valid_origin(current) else refresh_registration()


def authorized_audio_url(url, origin, secret=None):
    """Only allow our exact, unexpired Nabu Casa stream capability."""
    if not valid_origin(origin) or not isinstance(url, str):
        return False
    try:
        from urllib.parse import unquote
        p = urlsplit(url)
        base = urlsplit(origin)
        if (p.scheme != "https" or p.netloc != base.netloc or p.fragment
                or not p.path.startswith(base.path + "/")):
            return False
        path = unquote(p.path[len(base.path):])
        return verify(secret if secret is not None else stream_secret(), path, p.query) is not None
    except (OSError, TypeError, ValueError):
        return False
