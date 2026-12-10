"""Alexa voice-search orchestration; verified requests only, no LLM."""
from dataclasses import replace
from html import escape
from threading import RLock

from ask_sdk_core.dispatch_components import AbstractRequestHandler
from . import device_mapping, ma_search
from transport_guard import request_claims
from voice_selection import Dialogues, normalize, select
from voice_qualifiers import Query, parse_query

INTENTS = {
    "SearchTrackIntent": "track", "SearchAlbumIntent": "album",
    "SearchArtistIntent": "artist", "SearchPlaylistIntent": "playlist",
    "SearchRadioIntent": "radio", "SearchPodcastIntent": "podcast",
    "SearchMediaIntent": None, "SearchPodcastEpisodeIntent": "podcast_episode",
}
FOLLOWUPS = {"RepeatMediaChoicesIntent", "RejectMediaChoicesIntent", "ChooseCreatorIntent",
             "ChooseVersionIntent", "ChooseTitleIntent", "RefineProviderIntent", "ChooseLiveVersionIntent"}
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


def choices(handler, candidates, target_name=''):
    de = "; ".join(f"{i}. {describe(c, True)}" for i, c in enumerate(candidates, 1))
    en = "; ".join(f"{i}. {describe(c, False)}" for i, c in enumerate(candidates, 1))
    target_de = f" auf {target_name}" if target_name else ""
    target_en = f" on {target_name}" if target_name else ""
    return say(handler, f"Ich habe folgende Auswahl{target_de}: {de}. Welche Nummer möchtest du hören?",
               f"Here are the options{target_en}: {en}. Which number would you like to play?", True)


def provider_blocked(handler, candidates):
    de = "; ".join(describe(c, True) for c in candidates)
    en = "; ".join(describe(c, False) for c in candidates)
    return say(handler, f"Gefunden: {de}. Music Assistant kann den Anbieter noch nicht verbindlich erzwingen. Es wurde kein Wiedergabebefehl gesendet.",
               f"Found: {en}. Music Assistant cannot yet enforce the requested provider. No play command was sent.")


def play(handler, physical, target, members, candidate):
    result = ma_search.play_selected(physical, target, members, candidate)
    if result == "accepted":
        return say(handler, f"Wiedergabe angefordert: {describe(candidate, True)}.",
                   f"Playback requested: {describe(candidate, False)}.")
    if result == "target_changed":
        return say(handler, "Die Lautsprechergruppe hat sich geändert. Bitte suche erneut.",
                   "The speaker group changed. Please search again.")
    if result == "provider_lock_unsupported":
        return say(handler, "Music Assistant kann diesen Anbieter noch nicht verbindlich erzwingen. Es wurde nichts abgespielt.",
                   "Music Assistant cannot yet enforce this provider. Nothing was played.")
    if result == "busy":
        return say(handler, "Für dieses Wiedergabeziel läuft bereits ein Auftrag. Bitte versuche es erneut.",
                   "A playback request is already in progress for this target. Please try again.")
    if result in {"timeout", "unavailable", "invalid"}:
        return say(handler, "Die Wiedergabe konnte nicht vorbereitet werden. Es wurde kein Wiedergabebefehl gesendet.",
                   "Playback could not be prepared. No play command was sent.")
    return say(handler, "Ich konnte die Wiedergabe nicht bestätigen. Bitte prüfe Music Assistant.",
               "I could not confirm playback. Please check Music Assistant.")


class VoiceSearchHandler(AbstractRequestHandler):
    def can_handle(self, handler_input):
        intent = getattr(handler_input.request_envelope.request, "intent", None)
        return getattr(intent, "name", None) in set(INTENTS) | FOLLOWUPS | {"ChooseMediaIntent", "CancelMediaSearchIntent"}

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
        if intent in FOLLOWUPS or intent == "ChooseMediaIntent":
            d = dialogues.peek(device, session)
            if not d:
                return say(h, "Keine aktive Auswahl. Bitte suche erneut.", "No active selection. Please search again.")
            if d.origin_player != physical or (d.physical_player != physical and d.physical_player not in device_mapping.load_mapping().values()):
                dialogues.cancel(device, session)
                return say(h, "Die Gerätezuordnung hat sich geändert. Bitte suche erneut.",
                           "The device mapping changed. Please search again.")
            if intent == "RepeatMediaChoicesIntent":
                return choices(h, d.candidates, d.target_name)
            if intent == "RejectMediaChoicesIntent":
                dialogues.cancel(device, session)
                return say(h, "Keiner der Treffer ausgewählt. Bitte suche erneut.", "No result selected. Please search again.")
            if intent == "RefineProviderIntent":
                return self._refine_provider(h, device, session, physical, d)
            if intent in {"ChooseCreatorIntent", "ChooseVersionIntent", "ChooseTitleIntent", "ChooseLiveVersionIntent"}:
                field = {"ChooseCreatorIntent":"creator", "ChooseVersionIntent":"version", "ChooseTitleIntent":"title", "ChooseLiveVersionIntent":"version"}[intent]
                status, original, candidate = dialogues.consume_named(device, session, field, "live" if intent == "ChooseLiveVersionIntent" else slot(h, "query"))
                if status == "selected":
                    return play(h, original.physical_player, original.target, original.members, candidate)
                if status == "missing":
                    return say(h, "Keine aktive Auswahl. Bitte suche erneut.", "No active selection. Please search again.")
                return choices(h, original.candidates, original.target_name)

        if intent == "ChooseMediaIntent":
            raw = slot(h, "number")
            number = int(raw) if isinstance(raw, str) and raw in {"1", "2", "3", "4", "5"} else None
            status, d, candidate = dialogues.consume(device, session, number)
            if status == "missing":
                return say(h, "Keine aktive Auswahl. Bitte suche erneut.", "No active selection. Please search again.")
            if status == "invalid":
                return choices(h, d.candidates, d.target_name)
            if d.origin_player != physical or (d.physical_player != physical and d.physical_player not in device_mapping.load_mapping().values()):
                return say(h, "Die Gerätezuordnung hat sich geändert. Bitte suche erneut.",
                           "The device mapping changed. Please search again.")
            return play(h, d.physical_player, d.target, d.members, candidate)

        dialogues.cancel(device, session)
        query = slot(h, "query")
        if not isinstance(query, str) or not query.strip():
            return say(h, "Bitte nenne einen Titel oder ein Medium.", "Please name a title or media item.")
        german = (getattr(h.request_envelope.request, "locale", "") or "").startswith("de")
        parsed = Query(query) if intent == "SearchMediaIntent" else parse_query(query, german)
        if parsed is None:
            return say(h, "Bitte nenne Titel, Künstler, Anbieter und Raum eindeutig.",
                       "Please specify the title, artist, provider and room clearly.")
        if INTENTS[intent] == "podcast_episode" and not parsed.podcast:
            return say(h, "Bitte nenne die Folge und den Podcast, zum Beispiel: Spiele Podcastfolge Jahresrückblick aus dem Podcast Lage der Nation.",
                       "Please name the episode and its parent podcast.")
        if parsed.qualified:
            allowed = tuple(device_mapping.load_mapping().values()) if parsed.room or parsed.group else ()
            result = ma_search.search_media(physical, parsed.title, INTENTS[intent],
                provider=parsed.provider, creator=parsed.creator, room=parsed.room, allowed=allowed, podcast=parsed.podcast, **({"group":parsed.group} if parsed.group else {}))
        else:
            result = ma_search.search_media(physical, parsed.title, INTENTS[intent])
        if result.status == "timeout":
            return say(h, "Die Suche hat zu lange gedauert. Bitte versuche es erneut.", "Search timed out. Please try again.")
        if result.status == "target_unavailable":
            return say(h, "Das Wiedergabeziel ist nicht verfügbar.", "The playback target is unavailable.")
        if result.status == "unsupported":
            return say(h, "Dieser Medientyp ist mit der aktuellen Schnittstelle nicht verfügbar.", "This media type is unavailable with the current API.")
        if result.status.startswith("group_") or result.status == "alias_invalid":
            return say(h, "Die Gruppe oder der Alias ist nicht eindeutig verfügbar.", "The group or alias is not uniquely available.")
        if result.status == "room_grouped":
            return say(h, "Der genannte Lautsprecher ist Teil einer Gruppe. Bitte löse ihn zuerst aus der Gruppe.",
                       "The named speaker belongs to a group. Please ungroup it first.")
        if result.status.startswith("room_"):
            return say(h, "Der Raum ist nicht eindeutig verfügbar. Bitte nenne den exakten Lautsprechernamen.",
                       "The room is not uniquely available. Please name the exact speaker.")
        if result.status.startswith("podcast_"):
            return say(h, "Der Podcast wurde nicht eindeutig gefunden. Bitte nenne den genauen Namen und gegebenenfalls den Anbieter.",
                       "The podcast was not uniquely identified. Please specify its exact name and provider.")
        if result.status == "provider_unavailable":
            return say(h, "Der gewünschte Anbieter ist nicht verfügbar.",
                       "The requested provider is unavailable.")
        if result.status == "refine":
            return say(h, "Zu viele Treffer. Bitte suche genauer.", "Too many results. Please refine your search.")
        if result.status != "ok":
            return say(h, "Die Suche ist zurzeit nicht verfügbar.", "Search is currently unavailable.")
        selection = select(parsed.title, result.candidates, INTENTS[intent], provider=parsed.provider)
        if selection.status == "not_found":
            return say(h, "Ich habe keinen passenden Treffer gefunden.", "I found no matching result.")
        if selection.status not in {"choose", "exact"}:
            return say(h, "Bitte präzisiere deine Suche.", "Please make your search more specific.")
        # Generic search never plays automatically. Typed play may auto-dispatch
        # only a unique exact result, and only on an individual speaker.
        if selection.status == "exact" and intent != "SearchMediaIntent" and not parsed.qualified and len(result.members) == 1:
            return play(h, physical, result.target, result.members, selection.candidates[0])
        candidates = selection.candidates
        if not ma_search.strict_selection_supported(result, candidates):
            return provider_blocked(h, candidates)
        if len({normalize(describe(c, True)) for c in candidates}) != len(candidates):
            return say(h, "Die Treffer lassen sich nicht eindeutig unterscheiden. Bitte suche genauer.",
                       "The results cannot be distinguished. Please refine your search.")
        playback_player = result.physical_player or physical
        target_name = result.target_name or parsed.room or parsed.group or ""
        if not dialogues.open(device, session, result.target, candidates, result.members,
                              playback_player, physical, target_name, parsed, INTENTS[intent]):
            return say(h, "Die Auswahl konnte nicht geöffnet werden.", "Could not open the selection.")
        return choices(h, candidates, target_name)


    def _refine_provider(self, h, device, session, physical, d):
        provider = slot(h, "query")
        if not isinstance(provider, str) or not 1 <= len(provider.strip()) <= 100 or not isinstance(d.query, Query):
            return choices(h, d.candidates, d.target_name)
        parsed = replace(d.query, provider=provider.strip(), qualified=True)
        allowed = tuple(device_mapping.load_mapping().values()) if parsed.room or parsed.group else ()
        result = ma_search.search_media(physical, parsed.title, d.media_type,
            provider=parsed.provider, creator=parsed.creator, room=parsed.room,
            allowed=allowed, podcast=parsed.podcast, **({"group":parsed.group} if parsed.group else {}))
        if result.status != "ok":
            message = {"timeout": ("Die Suche hat zu lange gedauert.", "Search timed out."),
                       "provider_unavailable": ("Der Anbieter ist nicht verfügbar.", "The provider is unavailable."),
                       "refine": ("Zu viele Treffer.", "Too many results.")}.get(result.status,
                       ("Die neue Suche ist fehlgeschlagen.", "The new search failed."))
            dialogues.cancel(device, session)
            return say(h, message[0] + " Bitte suche erneut.", message[1] + " Please search again.")
        if (result.target != d.target or result.members != d.members
                or (result.physical_player or physical) != d.physical_player):
            dialogues.cancel(device, session)
            return say(h, "Das Wiedergabeziel hat sich geändert. Bitte suche erneut.",
                       "The playback target changed. Please search again.")
        selection = select(parsed.title, result.candidates, d.media_type, provider=parsed.provider)
        if selection.status not in {"choose", "exact"} or len({normalize(describe(c, True)) for c in selection.candidates}) != len(selection.candidates):
            dialogues.cancel(device, session)
            return say(h, "Keine eindeutige neue Auswahl. Bitte suche erneut.",
                       "No distinct new selection. Please search again.")
        if not ma_search.strict_selection_supported(result, selection.candidates):
            dialogues.cancel(device, session)
            return provider_blocked(h, selection.candidates)
        if not dialogues.revise(device, session, d, selection.candidates, parsed):
            return say(h, "Die Auswahl ist abgelaufen. Bitte suche erneut.", "The selection expired. Please search again.")
        return choices(h, selection.candidates, d.target_name)
