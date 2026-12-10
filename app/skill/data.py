# -*- coding: utf-8 -*-
import gettext
_ = gettext.gettext

from contextlib import contextmanager
from contextvars import ContextVar
from werkzeug.local import LocalProxy
from shared_store import store
import os
import sys

# Fuege /app/src/ zum Python-Pfad hinzu
_app_src = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _app_src not in sys.path:
    sys.path.insert(0, _app_src)

WELCOME_MSG = _("")
HELP_MSG = _("Welcome to {}. You can play, stop, resume listening.  How can I help you ?")
UNHANDLED_MSG = _("Sorry, I could not understand what you've just said.")
CANNOT_SKIP_MSG = _("This is radio, you have to wait for previous or next track to play.")
RESUME_MSG = _("Resuming {}")
NOT_POSSIBLE_MSG = _("This is radio, you can not do that.  You can ask me to stop or pause to stop listening.")
STOP_MSG = _("")
DEVICE_NOT_SUPPORTED = _("Sorry, this skill is not supported on this device")
DEVICE_NOT_MAPPED_MSG = _("This device is not paired with a Music Assistant player yet. Please configure it on the status page.")
MA_COMMAND_FAILED_MSG = _("Sorry, I could not reach Music Assistant to skip the track.")

_scope = ContextVar("alexa_request_scope", default=None)


def _format(payload):
    payload = payload or {}
    artist = payload.get("artist") or ""
    album = payload.get("album") or ""
    image = payload.get("imageUrl") or ""
    return {
        "audioSources": payload.get("streamUrl") or "",
        "backgroundImageSource": image, "coverImageSource": image,
        "headerAttributionImage": "", "headerTitle": "", "headerSubtitle": "",
        "primaryText": payload.get("title") or "",
        "secondaryText": " - ".join(str(x) for x in (artist, album) if x),
    }


@contextmanager
def request_scope():
    token = _scope.set({"player_id": None, "locale": "", "info": _format(None), "version": None})
    try:
        yield
    finally:
        _scope.reset(token)


def bind_request(player_id, locale):
    _scope.set({"player_id": player_id, "locale": locale or "", "info": _format(None), "version": None})


def _metadata_view():
    scope = _scope.get()
    return scope["info"] if scope is not None else _format(store.latest_ma())


info = LocalProxy(_metadata_view)


def localized(german, english):
    scope = _scope.get()
    locale = scope["locale"] if scope is not None else ""
    return german if locale.lower().startswith("de") else english


def missing_stream_message():
    scope = _scope.get()
    if scope is not None and not scope.get("player_id") and store.latest_ma():
        return localized(
            "Bitte ordne dieses Alexa-Gerät in der Geräteverwaltung einem Music-Assistant-Player zu.",
            "Please pair this Alexa device with its Music Assistant player in device settings.")
    return localized(
        "Music Assistant ist verbunden. Starte zuerst Musik auf diesem Lautsprecher.",
        "Music Assistant is connected. Start playback on this speaker first.")


def current_target():
    scope = _scope.get()
    return (scope.get("player_id"), scope.get("version")) if scope is not None else (None, None)


def get_latest(*args, **kwargs):
    scope = _scope.get()
    snapshot = (store.select_ma(scope["player_id"]) if scope["player_id"] else None) if scope is not None else store.latest_ma()
    if scope is not None:
        _scope.set({**scope, "info": _format(snapshot), "version": snapshot["version"] if snapshot else None})
    return {"changed": bool(snapshot)}
