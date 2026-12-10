"""Alexa voice-search orchestration; verified requests only, no LLM."""
from html import escape
from threading import RLock

from ask_sdk_core.dispatch_components import AbstractRequestHandler
from . import device_mapping, ma_search
from transport_guard import request_claims
from voice_selection import Dialogues, normalize, select

INTENTS = {
    "SearchTrackIntent": "track", "SearchAlbumIntent": "album",
    "SearchArtistIntent": "artist", "SearchPlaylistIntent": "playlist",
    "SearchRadioIntent": "radio", "SearchPodcastIntent": "podcast",
    "SearchMediaIntent": None,
}
dialogues = Dialogues()
_lock = RLock()
_busy = set()
MAX_BUSY = 128
LABELS = {
    "track": ("Lied", "song"), "album": ("Album", "album"),
    "artist": ("Künstler", "artist"), "playlist": ("Playlist", "playlist"),
    "radio": ("Radiosender", "radio station"), "podcast": ("Podcast", "podcast"),
    "podcast_episode": ("Podcastfolge", "podcast episode"),
}


def context(handler):
    env = handler.request_envelope
    device = getattr(getattr(getattr(env.context, "system", None), "device", None), "device_id", None)
    session = getattr(getattr(env, "session", None), "session_id", None)
    return device, session


def say(handler, de, en, reprompt=False):
    german = (getattr(handler.request_envelope.request, "locale", "") or "").startswith("de")
    speech = de if german else en
    r = handler.response_builder.speak(escape(speech, quote=False))
    if reprompt:
        r.ask(escape("Welche Nummer?" if german else "Which number?"))
    return r.set_should_end_session(not reprompt).response


def slot(handler, name):
    s = getattr(handler.request_envelope.request.intent, "slots", None) or {}
    return getattr(s.get(name), "value", None)


def cancel_dialogue(handler):
    return dialogues.cancel(*context(handler))


def describe(candidate, german):
    kind = LABELS.get(candidate.media_type, ("Medium", "media"))[0 if german else 1]
    parts = [candidate.title, candidate.creator, candidate.version, kind, candidate.provider]
    return ", ".join(str(p)[:120] for p in parts if p)


def choices(handler, candidates):
    de = "; ".join(f"{i}. {describe(c, True)}" for i, c in enumerate(candidates, 1))
    en = "; ".join(f"{i}. {describe(c, False)}" for i, c in enumerate(candidates, 1))
    return say(handler, f"Ich habe folgende Auswahl: {de}. Welche Nummer möchtest du hören?",
               f"Here are the options: {en}. Which number would you like to play?", True)


def play(handler, physical, target, members, candidate):
    result = ma_search.play_selected(physical, target, members, candidate)
    if result == "accepted":
        return say(handler, f"Wiedergabe angefordert: {describe(candidate, True)}.",
                   f"Playback requested: {describe(candidate, False)}.")
    if result == "target_changed":
        return say(handler, "Die Lautsprechergruppe hat sich geändert. Bitte suche erneut.",
                   "The speaker group changed. Please search again.")
    return say(handler, "Ich konnte die Wiedergabe nicht bestätigen. Bitte prüfe Music Assistant.",
               "I could not confirm playback. Please check Music Assistant.")


class VoiceSearchHandler(AbstractRequestHandler):
    def can_handle(self, handler_input):
        intent = getattr(handler_input.request_envelope.request, "intent", None)
        return getattr(intent, "name", None) in set(INTENTS) | {"ChooseMediaIntent", "CancelMediaSearchIntent"}

    def handle(self, handler_input):
        h = handler_input
        device, session = context(h)
        physical = device_mapping.get_physical_player_for_device(device)
        if not device or not session or not physical:
            return say(h, "Dieses Gerät ist nicht gekoppelt oder die Sitzung fehlt.",
                       "This device is not paired or the session is missing.")
        request = h.request_envelope.request
        if not request_claims.claim(device, getattr(request, "request_id", None)):
            return h.response_builder.set_should_end_session(True).response
        with _lock:
            if device in _busy or len(_busy) >= MAX_BUSY:
                return say(h, "Eine Anfrage läuft bereits. Bitte versuche es erneut.",
                           "A request is already in progress. Please try again.")
            _busy.add(device)
        try:
            return self._handle(h, device, session, physical, request.intent.name)
        finally:
            with _lock:
                _busy.discard(device)

    def _handle(self, h, device, session, physical, intent):
        if intent == "CancelMediaSearchIntent":
            dialogues.cancel(device, session)
            return say(h, "Auswahl abgebrochen.", "Selection cancelled.")
        if intent == "ChooseMediaIntent":
            raw = slot(h, "number")
            number = int(raw) if isinstance(raw, str) and raw in {"1", "2", "3", "4", "5"} else None
            status, d, candidate = dialogues.consume(device, session, number)
            if status == "missing":
                return say(h, "Keine aktive Auswahl. Bitte suche erneut.", "No active selection. Please search again.")
            if status == "invalid":
                return choices(h, d.candidates)
            if d.physical_player != physical:
                return say(h, "Die Gerätezuordnung hat sich geändert. Bitte suche erneut.",
                           "The device mapping changed. Please search again.")
            return play(h, physical, d.target, d.members, candidate)

        dialogues.cancel(device, session)
        query = slot(h, "query")
        if not isinstance(query, str) or not query.strip():
            return say(h, "Bitte nenne einen Titel oder ein Medium.", "Please name a title or media item.")
        result = ma_search.search_media(physical, query, INTENTS[intent])
        if result.status == "refine":
            return say(h, "Zu viele Treffer. Bitte suche genauer.", "Too many results. Please refine your search.")
        if result.status != "ok":
            return say(h, "Die Suche ist zurzeit nicht verfügbar.", "Search is currently unavailable.")
        selection = select(query, result.candidates, INTENTS[intent])
        if selection.status == "not_found":
            return say(h, "Ich habe keinen passenden Treffer gefunden.", "I found no matching result.")
        if selection.status not in {"choose", "exact"}:
            return say(h, "Bitte präzisiere deine Suche.", "Please make your search more specific.")
        # Generic search never plays automatically. Typed play may auto-dispatch
        # only a unique exact result, and only on an individual speaker.
        if selection.status == "exact" and intent != "SearchMediaIntent" and len(result.members) == 1:
            return play(h, physical, result.target, result.members, selection.candidates[0])
        candidates = selection.candidates
        if len({normalize(describe(c, True)) for c in candidates}) != len(candidates):
            return say(h, "Die Treffer lassen sich nicht eindeutig unterscheiden. Bitte suche genauer.",
                       "The results cannot be distinguished. Please refine your search.")
        if not dialogues.open(device, session, result.target, candidates, result.members, physical):
            return say(h, "Die Auswahl konnte nicht geöffnet werden.", "Could not open the selection.")
        return choices(h, candidates)
