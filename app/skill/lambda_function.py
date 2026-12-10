# -*- coding: utf-8 -*-

import logging
import gettext
import os
from ask_sdk.standard import StandardSkillBuilder
from ask_sdk_core.dispatch_components import (
    AbstractRequestHandler, AbstractExceptionHandler,
    AbstractRequestInterceptor, AbstractResponseInterceptor)
from ask_sdk_core.utils import is_request_type, is_intent_name
from ask_sdk_core.handler_input import HandlerInput
from ask_sdk_model import Response

from . import data, util, device_mapping, ma_control
from playback_ledger import ledger
from transport_guard import request_claims
from pairing_challenges import challenges
from .voice_handlers import VoiceSearchHandler, cancel_dialogue


def _speech(handler_input, german, english):
    locale = getattr(handler_input.request_envelope.request, 'locale', '') or ''
    return german if locale.lower().startswith('de') else english

sb = StandardSkillBuilder()
# sb = StandardSkillBuilder(
#     table_name=data.jingle["db_table"], auto_create_table=True)
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


class _ComponentFilter(logging.Filter):
    """Inject a `component` attribute based on logger name.

    This makes it easy to tell whether a message came from the
    API, the Alexa Skill code (Skill), or the UI/Web app.
    """
    def filter(self, record):
        name = (record.name or "")
        path = (getattr(record, 'pathname', '') or '')
        norm_path = path.replace(os.sep, '/') if path else ''
        if name.startswith('music_assistant_api') or name.startswith('ma_routes'):
            record.component = 'API'
        elif name.startswith('alexa') or name == 'lambda_function' or name.startswith('ask_sdk'):
            record.component = 'Skill'
        elif norm_path:
            if "/app/skill/" in norm_path:
                record.component = 'Skill'
            elif "/app/music_assistant_api/" in norm_path or "/app/alexa_api/" in norm_path:
                record.component = 'API'
            elif "/app/endpoints/" in norm_path or norm_path.endswith("/app.py"):
                record.component = 'UI/Web'
            else:
                record.component = 'UI/Web'
        else:
            record.component = 'UI/Web'
        return True


_filter = _ComponentFilter()
root_logger = logging.getLogger()
root_logger.addFilter(_filter)

# Ensure every LogRecord has a `component` attribute so formatters
# that reference %(component)s don't fail for third-party loggers
# (e.g. werkzeug) which may emit records before filters run.
_orig_log_record_factory = logging.getLogRecordFactory()

def _log_record_factory(*args, **kwargs):
    record = _orig_log_record_factory(*args, **kwargs)
    if not hasattr(record, 'component'):
        name = (getattr(record, 'name', '') or '')
        path = (getattr(record, 'pathname', '') or '')
        norm_path = path.replace(os.sep, '/') if path else ''
        if name.startswith('music_assistant_api') or name.startswith('ma_routes'):
            record.component = 'API'
        elif name.startswith('alexa') or name == 'lambda_function' or name.startswith('ask_sdk'):
            record.component = 'Skill'
        elif norm_path:
            if "/app/skill/" in norm_path:
                record.component = 'Skill'
            elif "/app/music_assistant_api/" in norm_path or "/app/alexa_api/" in norm_path:
                record.component = 'API'
            elif "/app/endpoints/" in norm_path or norm_path.endswith("/app.py"):
                record.component = 'UI/Web'
            else:
                record.component = 'UI/Web'
        else:
            record.component = 'UI/Web'
    return record

logging.setLogRecordFactory(_log_record_factory)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(component)s] %(name)s %(message)s",
    datefmt="%H:%M:%S %Y-%m-%d %z"
)

def _supports_apl(handler_input):
    try:
        interfaces = handler_input.request_envelope.context.system.device.supported_interfaces
        return getattr(interfaces, "alexa_presentation_apl", None) is not None
    except AttributeError:
        return False


def _get_stream_url(request):
    """Return (url, audio_data) where url is resolved from util.audio_data.

    Handles multiple shapes returned by util.audio_data and never raises.
    """
    try:
        audio = util.audio_data(request)
    except Exception:
        audio = None

    url = None
    if isinstance(audio, dict):
        url = (audio.get('url') or audio.get('audioSources') or
               audio.get('audio_sources') or audio.get('stream') or '')
    elif isinstance(audio, str):
        url = audio

    if url == '':
        url = None
    return url, audio

# ######################### INTENT HANDLERS #########################
# This section contains handlers for the built-in intents and generic
# request handlers like launch, session end, skill events etc.

class CheckAudioInterfaceHandler(AbstractRequestHandler):
    """Check if device supports audio play.

    This can be used as the first handler to be checked, before invoking
    other handlers, thus making the skill respond to unsupported devices
    without doing much processing.
    """
    def can_handle(self, handler_input):
        # type: (HandlerInput) -> bool
        if (handler_input.request_envelope.context and 
            handler_input.request_envelope.context.system and 
            handler_input.request_envelope.context.system.device and
            handler_input.request_envelope.context.system.device.supported_interfaces):
            # Since skill events won't have device information
            return handler_input.request_envelope.context.system.device.supported_interfaces.audio_player is None
        else:
            return False

    def handle(self, handler_input):
        # type: (HandlerInput) -> Response
        logger.info("In CheckAudioInterfaceHandler")
        _ = handler_input.attributes_manager.request_attributes["_"]
        handler_input.response_builder.speak(
            _(data.DEVICE_NOT_SUPPORTED)).set_should_end_session(True)
        return handler_input.response_builder.response


class SkillEventHandler(AbstractRequestHandler):
    """Close session for skill events or when session ends.

    Handler to handle session end or skill events (SkillEnabled,
    SkillDisabled etc.)
    """
    def can_handle(self, handler_input):
        # type: (HandlerInput) -> bool
        return (handler_input.request_envelope.request.object_type.startswith(
            "AlexaSkillEvent") or
                is_request_type("SessionEndedRequest")(handler_input))

    def handle(self, handler_input):
        # type: (HandlerInput) -> Response
        logger.info("In SkillEventHandler")
        if is_request_type("SessionEndedRequest")(handler_input):
            cancel_dialogue(handler_input)
        return handler_input.response_builder.response


class LaunchRequestOrPlayAudioHandler(AbstractRequestHandler):
    """Launch radio for skill launch or PlayAudio intent."""
    def can_handle(self, handler_input):
        # type: (HandlerInput) -> bool
        return (is_request_type("LaunchRequest")(handler_input) or
                is_intent_name("PlayAudio")(handler_input))

    def handle(self, handler_input):
        # type: (HandlerInput) -> Response
        logger.info("In LaunchRequestOrPlayAudioHandler")

        _ = handler_input.attributes_manager.request_attributes["_"]
        request = handler_input.request_envelope.request
        device_id = _device_id_from(handler_input)
        if not device_mapping.get_physical_player_for_device(device_id):
            code = challenges.issue(device_id)
            if code:
                digits = " ".join(code)
                message = _speech(handler_input,
                    f"Dieses Gerät muss einmalig gekoppelt werden. Dein Code lautet {digits}. Gib ihn in der Geräteverwaltung ein.",
                    f"This device needs one-time pairing. Your code is {digits}. Enter it in device settings.")
            else:
                message = _speech(handler_input, "Dieses Gerät konnte nicht identifiziert werden.",
                                  "This device could not be identified.")
            handler_input.response_builder.speak(message).set_should_end_session(True)
            return handler_input.response_builder.response
        url, _audio = _get_stream_url(request)
        logger.info("Stream URL present: %s", bool(url))

        if not url:
            logger.warning("No streamUrl available for Launch/Play request")
            handler_input.response_builder.speak(data.missing_stream_message()).set_should_end_session(True)
            return handler_input.response_builder.response

        logger.info("Starting requested audio stream")
        return util.play(
            url=url,
            offset=0,
            text=data.WELCOME_MSG,
            response_builder=handler_input.response_builder,
            supports_apl=_supports_apl(handler_input),
            device_id=_device_id_from(handler_input)
        )


class HelpIntentHandler(AbstractRequestHandler):
    """Handler for providing help information to user."""
    def can_handle(self, handler_input):
        # type: (HandlerInput) -> bool
        return is_intent_name("AMAZON.HelpIntent")(handler_input)

    def handle(self, handler_input):
        # type: (HandlerInput) -> Response
        logger.info("In HelpIntentHandler")
        help_text = _speech(handler_input,
            'Music Assistant ist verbunden. Wähle Musik in Music Assistant aus. Du kannst die Wiedergabe starten, pausieren oder stoppen.',
            'Music Assistant is connected. Select music in Music Assistant. You can play, pause or stop playback.')
        handler_input.response_builder.speak(help_text).ask(_speech(handler_input,
            'Wie kann ich dir helfen?', 'How can I help?')).set_should_end_session(False)
        return handler_input.response_builder.response


class UnhandledIntentHandler(AbstractRequestHandler):
    """Handler for fallback intent, for unmatched utterances.

    2018-July-12: AMAZON.FallbackIntent is currently available in all
    English locales. This handler will not be triggered except in that
    locale, so it can be safely deployed for any locale. More info
    on the fallback intent can be found here:
    https://developer.amazon.com/docs/custom-skills/standard-built-in-intents.html#fallback
    """
    def can_handle(self, handler_input):
        # type: (HandlerInput) -> bool
        return is_intent_name("AMAZON.FallbackIntent")(handler_input)

    def handle(self, handler_input):
        # type: (HandlerInput) -> Response
        logger.info("In UnhandledIntentHandler")
        _ = handler_input.attributes_manager.request_attributes["_"]
        handler_input.response_builder.speak(
            _(data.UNHANDLED_MSG)).set_should_end_session(True)
        return handler_input.response_builder.response


def _device_id_from(handler_input):
    try:
        return handler_input.request_envelope.context.system.device.device_id
    except Exception:
        return None


def _claim_command(handler_input):
    request = handler_input.request_envelope.request
    return request_claims.claim(_device_id_from(handler_input), getattr(request, "request_id", None))


def _sync_to_ma_unless_echo(handler_input, command):
    player_id = device_mapping.get_physical_player_for_device(_device_id_from(handler_input))
    if player_id and not _claim_command(handler_input):
        return "duplicate"
    outcome = ma_control.forward_transport(player_id, command)
    logger.info("Transport %s outcome: %s", command, outcome)
    return outcome


class NextOrPreviousIntentHandler(AbstractRequestHandler):
    """Handler for next or previous intents.

    Routed to Music Assistant (not Alexa's own AudioPlayer) since MA is
    the source of truth for what plays next in flow/radio mode. Requires
    the requesting device to be paired with an MA player_id via /devices.
    """
    def can_handle(self, handler_input):
        # type: (HandlerInput) -> bool
        return (is_intent_name("AMAZON.NextIntent")(handler_input) or
                is_intent_name("AMAZON.PreviousIntent")(handler_input))

    def handle(self, handler_input):
        # type: (HandlerInput) -> Response
        logger.info("In NextOrPreviousIntentHandler")
        _ = handler_input.attributes_manager.request_attributes["_"]

        intent_name = handler_input.request_envelope.request.intent.name
        command = "next" if intent_name == "AMAZON.NextIntent" else "previous"

        device_id = _device_id_from(handler_input)
        player_id = device_mapping.get_physical_player_for_device(device_id)
        if not player_id:
            logger.warning("No MA player mapped for requesting device")
            handler_input.response_builder.speak(
                _(data.DEVICE_NOT_MAPPED_MSG)).set_should_end_session(True)
            return handler_input.response_builder.response

        if not _claim_command(handler_input):
            return handler_input.response_builder.set_should_end_session(True).response
        if not ma_control.send_player_command(player_id, command):
            handler_input.response_builder.speak(
                _(data.MA_COMMAND_FAILED_MSG)).set_should_end_session(True)
            return handler_input.response_builder.response

        handler_input.response_builder.set_should_end_session(True)
        return handler_input.response_builder.response


class CancelOrStopIntentHandler(AbstractRequestHandler):
    """Handler for cancel and stop intents."""
    def can_handle(self, handler_input):
        # type: (HandlerInput) -> bool
        return (is_intent_name("AMAZON.CancelIntent")(handler_input) or
                is_intent_name("AMAZON.StopIntent")(handler_input))

    def handle(self, handler_input):
        # type: (HandlerInput) -> Response
        logger.info("In CancelOrStopIntentHandler")
        cancel_dialogue(handler_input)
        if is_intent_name("AMAZON.CancelIntent")(handler_input):
            # Cancel is conversational, not a transport stop. Replayed cancel
            # requests must not stop music after consuming the dialogue.
            return handler_input.response_builder.speak(_speech(handler_input, "Auswahl abgebrochen.", "Selection cancelled.")).set_should_end_session(True).response
        _ = handler_input.attributes_manager.request_attributes["_"]
        outcome = _sync_to_ma_unless_echo(handler_input, "stop")
        if outcome == "duplicate":
            return handler_input.response_builder.response
        return util.stop(_(data.STOP_MSG), handler_input.response_builder, supports_apl=_supports_apl(handler_input))


class PauseIntentHandler(AbstractRequestHandler):
    """Handler for AMAZON.PauseIntent."""
    def can_handle(self, handler_input):
        # type: (HandlerInput) -> bool
        return is_intent_name("AMAZON.PauseIntent")(handler_input)

    def handle(self, handler_input):
        # type: (HandlerInput) -> Response
        logger.info("In PauseIntentHandler")
        _ = handler_input.attributes_manager.request_attributes["_"]
        session_new = False
        if getattr(handler_input.request_envelope, 'session', None):
            session_new = bool(handler_input.request_envelope.session.new)

        outcome = _sync_to_ma_unless_echo(handler_input, "pause")
        if outcome == "duplicate":
            return handler_input.response_builder.response

        return util.pause(text=None,
                  response_builder=handler_input.response_builder,
                  supports_apl=_supports_apl(handler_input),
                  session_new=session_new)


def _resume_playback(handler_input, announce_errors=True):
    """Use one MA-owned resume path for voice and physical Play buttons."""
    request = handler_input.request_envelope.request
    response = handler_input.response_builder
    outcome = _sync_to_ma_unless_echo(handler_input, "resume")
    if outcome in {"forwarded", "forwarded_group", "duplicate", "uncertain"}:
        return response.set_should_end_session(True).response
    if outcome != "echo":
        if announce_errors:
            response.speak(_speech(handler_input,
                "Music Assistant konnte die Wiedergabe nicht fortsetzen.",
                "Music Assistant could not resume playback."))
        return response.set_should_end_session(True).response

    url, _audio = _get_stream_url(request)
    if not url:
        if announce_errors:
            response.speak(_speech(handler_input, "Der Audiostream ist zurzeit nicht erreichbar.",
                                   "The audio stream is currently unavailable."))
        return response.set_should_end_session(True).response

    return util.play(
        url=url, offset=util.get_resume_offset(_device_id_from(handler_input), url),
        text=data.WELCOME_MSG, response_builder=response,
        supports_apl=_supports_apl(handler_input), announce_errors=announce_errors,
        device_id=_device_id_from(handler_input))


class ResumeIntentHandler(AbstractRequestHandler):
    """MA owns voice resume and group routing."""
    def can_handle(self, handler_input):
        return is_intent_name("AMAZON.ResumeIntent")(handler_input)

    def handle(self, handler_input):
        logger.info("In ResumeIntentHandler")
        return _resume_playback(handler_input)


class StartOverIntentHandler(AbstractRequestHandler):
    """Handler for AMAZON.StartOverIntent: restart the current track.

    Routed to Music Assistant, same as Next/Previous. Distinct from
    Previous, which skips to the prior track.
    """
    def can_handle(self, handler_input):
        # type: (HandlerInput) -> bool
        return is_intent_name("AMAZON.StartOverIntent")(handler_input)

    def handle(self, handler_input):
        # type: (HandlerInput) -> Response
        logger.info("In StartOverIntentHandler")
        _ = handler_input.attributes_manager.request_attributes["_"]

        device_id = _device_id_from(handler_input)
        player_id = device_mapping.get_physical_player_for_device(device_id)
        if not player_id:
            logger.warning("No MA player mapped for requesting device")
            handler_input.response_builder.speak(
                _(data.DEVICE_NOT_MAPPED_MSG)).set_should_end_session(True)
            return handler_input.response_builder.response

        if not _claim_command(handler_input):
            return handler_input.response_builder.set_should_end_session(True).response
        if not ma_control.send_player_command(player_id, "start_over"):
            handler_input.response_builder.speak(
                _(data.MA_COMMAND_FAILED_MSG)).set_should_end_session(True)
            return handler_input.response_builder.response

        handler_input.response_builder.set_should_end_session(True)
        return handler_input.response_builder.response


class LoopOrShuffleIntentHandler(AbstractRequestHandler):
    """Handler for loop on/off, shuffle on/off intent."""
    def can_handle(self, handler_input):
        # type: (HandlerInput) -> bool
        return (is_intent_name("AMAZON.LoopOnIntent")(handler_input) or
                is_intent_name("AMAZON.LoopOffIntent")(handler_input) or
                is_intent_name("AMAZON.ShuffleOnIntent")(handler_input) or
                is_intent_name("AMAZON.ShuffleOffIntent")(handler_input))

    def handle(self, handler_input):
        # type: (HandlerInput) -> Response
        logger.info("In LoopOrShuffleIntentHandler")

        _ = handler_input.attributes_manager.request_attributes["_"]
        speech = _(data.NOT_POSSIBLE_MSG)
        return handler_input.response_builder.speak(speech).response

# ###################################################################

# ########## AUDIOPLAYER INTERFACE HANDLERS #########################
# This section contains handlers related to Audioplayer interface

def _record_playback_event(handler_input, state):
    request = handler_input.request_envelope.request
    diagnostic = ledger.event(
        _device_id_from(handler_input), getattr(request, "token", None),
        state, getattr(request, "offset_in_milliseconds", None))
    if diagnostic:
        logger.info("Playback timing: %s", diagnostic)
    else:
        logger.debug("Ignoring unmatched/stale playback callback: %s", state)


class PlaybackStartedHandler(AbstractRequestHandler):
    """AudioPlayer.PlaybackStarted Directive received.

    Confirming that the requested audio file began playing.
    Do not send any specific response.
    """
    def can_handle(self, handler_input):
        # type: (HandlerInput) -> bool
        return is_request_type("AudioPlayer.PlaybackStarted")(handler_input)

    def handle(self, handler_input):
        # type: (HandlerInput) -> Response
        logger.info("In PlaybackStartedHandler")
        logger.info("Playback started")
        _record_playback_event(handler_input, "started")
        return handler_input.response_builder.response

class PlaybackFinishedHandler(AbstractRequestHandler):
    """AudioPlayer.PlaybackFinished Directive received.

    Confirming that the requested audio file completed playing.
    Do not send any specific response.
    """
    def can_handle(self, handler_input):
        # type: (HandlerInput) -> bool
        return is_request_type("AudioPlayer.PlaybackFinished")(handler_input)

    def handle(self, handler_input):
        # type: (HandlerInput) -> Response
        logger.info("In PlaybackFinishedHandler")
        logger.info("Playback finished")
        _record_playback_event(handler_input, "finished")
        return handler_input.response_builder.response


class PlaybackStoppedHandler(AbstractRequestHandler):
    """AudioPlayer.PlaybackStopped Directive received.

    Confirming that the requested audio file stopped playing.
    Do not send any specific response.
    """
    def can_handle(self, handler_input):
        # type: (HandlerInput) -> bool
        return is_request_type("AudioPlayer.PlaybackStopped")(handler_input)

    def handle(self, handler_input):
        # type: (HandlerInput) -> Response
        logger.info("In PlaybackStoppedHandler")
        logger.info("Playback stopped")
        _record_playback_event(handler_input, "stopped")
        return handler_input.response_builder.response


class PlaybackNearlyFinishedHandler(AbstractRequestHandler):
    """MA owns queue advancement; never enqueue the current stream again."""
    def can_handle(self, handler_input):
        return is_request_type("AudioPlayer.PlaybackNearlyFinished")(handler_input)

    def handle(self, handler_input):
        logger.info("Playback nearly finished; queue advancement delegated to Music Assistant")
        _record_playback_event(handler_input, "nearly_finished")
        return handler_input.response_builder.response


class PlaybackFailedHandler(AbstractRequestHandler):
    """Do not generate recursive playback requests or speech from audio callbacks."""
    def can_handle(self, handler_input):
        return is_request_type("AudioPlayer.PlaybackFailed")(handler_input)

    def handle(self, handler_input):
        request = handler_input.request_envelope.request
        error_type = getattr(getattr(request, "error", None), "type", None)
        logger.warning("Playback failed: %s; automatic replay disabled", error_type)
        _record_playback_event(handler_input, "failed")
        return handler_input.response_builder.response


class ExceptionEncounteredHandler(AbstractRequestHandler):
    """Handler to handle exceptions from responses sent by AudioPlayer
    request.
    """
    def can_handle(self, handler_input):
        # type; (HandlerInput) -> bool
        return is_request_type("System.ExceptionEncountered")(handler_input)

    def handle(self, handler_input):
        # type: (HandlerInput) -> Response
        logger.info("\n**************** EXCEPTION *******************")
        logger.warning("Alexa reported a response exception")
        return handler_input.response_builder.response

# ###################################################################

# ########## APL INTERFACE HANDLERS #################################
# This section contains handlers related to APL interface

class APLUserEventHandler(AbstractRequestHandler):
    """Handler for APL UserEvent requests.

    This handles periodic metadata refresh events sent from the APL document.
    When the APL display sends a UserEvent with eventType='MetadataRefresh',
    this handler fetches the latest metadata from Music Assistant and sends
    an updated APL document to refresh the display.
    """
    def can_handle(self, handler_input):
        # type: (HandlerInput) -> bool
        if not is_request_type("Alexa.Presentation.APL.UserEvent")(handler_input):
            return False

        # Check if this is a metadata refresh event
        request = handler_input.request_envelope.request
        try:
            arguments = getattr(request, 'arguments', [])
            if arguments and len(arguments) > 0:
                event_type = arguments[0]
                return event_type == 'MetadataRefresh'
        except Exception:
            pass
        return False

    def handle(self, handler_input):
        # type: (HandlerInput) -> Response

        # Fetch latest metadata from Music Assistant
        changed = False
        try:
            result = data.get_latest()
            changed = bool(result and result.get('changed'))
            if changed:
                logger.info("Metadata changed")
            else:
                logger.debug("Metadata unchanged, skipping update")
        except Exception:
            logger.exception("Failed to fetch latest metadata")

        # Check if we have valid metadata
        if not data.info.get('audioSources'):
            logger.warning("No audio sources available for metadata refresh")
        else:
            # Send updated APL document with new metadata
            if changed:
                try:
                    util.update_apl_metadata(handler_input.response_builder)
                    logger.info("APL metadata update directive added to response")
                except Exception:
                    logger.exception("Failed to update APL metadata")

        # Always schedule the next refresh so polling continues.
        try:
            util.schedule_apl_refresh(handler_input.response_builder)
        except Exception:
            logger.exception("Failed to schedule APL refresh")

        # Explicitly keep session open to allow continued UserEvents
        return handler_input.response_builder.set_should_end_session(False).response

# ###################################################################

# ########## PLAYBACK CONTROLLER INTERFACE HANDLERS #################
# This section contains handlers related to Playback Controller interface
# https://developer.amazon.com/docs/custom-skills/playback-controller-interface-reference.html#requests

class PlayCommandHandler(AbstractRequestHandler):
    """Handler for Play command from hardware buttons or touch control.

    This handler handles the play command sent through hardware buttons such
    as remote control or the play control from Alexa-devices with a screen.
    """
    def can_handle(self, handler_input):
        # type: (HandlerInput) -> bool
        return is_request_type(
            "PlaybackController.PlayCommandIssued")(handler_input)

    def handle(self, handler_input):
        logger.info("In PlayCommandHandler")
        return _resume_playback(handler_input, announce_errors=False)


class NextOrPreviousCommandHandler(AbstractRequestHandler):
    """Handler for Next or Previous command from hardware buttons or touch
    control.

    This handler handles the next/previous command sent through hardware
    buttons such as remote control or the next/previous control from
    Alexa-devices with a screen.
    """
    def can_handle(self, handler_input):
        # type: (HandlerInput) -> bool
        return (is_request_type(
            "PlaybackController.NextCommandIssued")(handler_input) or
                is_request_type(
                    "PlaybackController.PreviousCommandIssued")(handler_input))

    def handle(self, handler_input):
        # type: (HandlerInput) -> Response
        logger.info("In NextOrPreviousCommandHandler")
        req_type = handler_input.request_envelope.request.object_type
        command = "next" if "Next" in req_type else "previous"

        device_id = _device_id_from(handler_input)
        player_id = device_mapping.get_physical_player_for_device(device_id)
        if player_id:
            if _claim_command(handler_input):
                ma_control.send_player_command(player_id, command)
        else:
            logger.warning("No MA player mapped for hardware command")

        return handler_input.response_builder.response


class PauseCommandHandler(AbstractRequestHandler):
    """Handler for Pause command from hardware buttons or touch control.

    This handler handles the pause command sent through hardware
    buttons such as remote control or the pause control from
    Alexa-devices with a screen.
    """
    def can_handle(self, handler_input):
        # type: (HandlerInput) -> bool
        return is_request_type("PlaybackController.PauseCommandIssued")(
            handler_input)

    def handle(self, handler_input):
        # type: (HandlerInput) -> Response
        logger.info("In PauseCommandHandler")
        if _sync_to_ma_unless_echo(handler_input, "pause") == "duplicate":
            return handler_input.response_builder.response
        return util.stop(text=None,
                         response_builder=handler_input.response_builder,
                         supports_apl=_supports_apl(handler_input))

# ###################################################################

# ################## EXCEPTION HANDLERS #############################
class CatchAllExceptionHandler(AbstractExceptionHandler):
    """Catch all exception handler, log exception and
    respond with custom message.
    """
    def can_handle(self, handler_input, exception):
        # type: (HandlerInput, Exception) -> bool
        return True

    def handle(self, handler_input, exception):
        # type: (HandlerInput, Exception) -> Response
        logger.info("In CatchAllExceptionHandler")
        logger.error("Skill handler failed: %s", type(exception).__name__)
        handler_input.response_builder.speak(_speech(handler_input,
            "Music Assistant ist verbunden, aber die Anfrage konnte nicht ausgeführt werden. Bitte prüfe die Wiedergabe in Music Assistant.",
            "Music Assistant is connected, but the request could not be completed. Please check playback in Music Assistant.")).set_should_end_session(True)

        return handler_input.response_builder.response

# ###################################################################

# ############# REQUEST / RESPONSE INTERCEPTORS #####################

class DeviceContextInterceptor(AbstractRequestInterceptor):
    """Bind metadata to the verified requesting Echo, not process-global state."""
    def process(self, handler_input):
        device_id = _device_id_from(handler_input)
        player_id = device_mapping.get_physical_player_for_device(device_id)
        locale = getattr(handler_input.request_envelope.request, "locale", "")
        data.bind_request(player_id, locale)

class RequestLogger(AbstractRequestInterceptor):
    """Log the alexa requests."""
    def process(self, handler_input):
        # type: (HandlerInput) -> None
        request = handler_input.request_envelope.request
        try:
            req_type = getattr(request, 'object_type', type(request).__name__)
            # Skip noisy APL UserEvent logs.
            if req_type == "Alexa.Presentation.APL.UserEvent":
                return

            # If this is an IntentRequest, log intent name and slots
            if hasattr(request, 'intent') and request.intent:
                intent_name = getattr(request.intent, 'name', None)
                slots = {}
                intent_slots = getattr(request.intent, 'slots', None)
                if intent_slots:
                    for slot_key, slot_obj in intent_slots.items():
                        slots[slot_key] = getattr(slot_obj, 'value', None)

                logger.info("Incoming Intent: %s", intent_name)
            else:
                logger.info("Incoming Request Type: %s", req_type)
        except Exception:
            logger.exception("Failed to log incoming request details")

        # Keep a debug-level dump of the full request for deep troubleshooting
        # Never log raw request envelopes or stream tokens.


class LocalizationInterceptor(AbstractRequestInterceptor):
    """Process the locale in request and load localized strings for response.

    This interceptors processes the locale in request, and loads the locale
    specific localization strings for the function `_`, that is used during
    responses.
    """
    def process(self, handler_input):
        # type: (HandlerInput) -> None
        locale = getattr(handler_input.request_envelope.request, 'locale', None)
        if locale:
            parts = locale.split("-")
            lang = parts[0]
            region = parts[1] if len(parts) > 1 else None

            mapping = {
                "fr": "fr-CA" if region == "CA" else "fr-FR",
                "it": "it-IT",
                "es": "es-ES",
                "pt": "pt-BR",
                "de": "de-DE",
            }

            locale_file_name = mapping.get(lang, locale)

            i18n = gettext.translation(
                'data', localedir='locales', languages=[locale_file_name],
                fallback=True)
            handler_input.attributes_manager.request_attributes[
                "_"] = i18n.gettext
        else:
            handler_input.attributes_manager.request_attributes[
                "_"] = gettext.gettext


class ResponseLogger(AbstractResponseInterceptor):
    """Log the alexa responses."""
    def process(self, handler_input, response):
        # type: (HandlerInput, Response) -> None
        logger.debug("Alexa response prepared")

# ###################################################################


# ############# REGISTER HANDLERS #####################
# Request Handlers
sb.add_request_handler(CheckAudioInterfaceHandler())
sb.add_request_handler(SkillEventHandler())
sb.add_request_handler(VoiceSearchHandler())
sb.add_request_handler(LaunchRequestOrPlayAudioHandler())
sb.add_request_handler(PlayCommandHandler())
sb.add_request_handler(HelpIntentHandler())
sb.add_request_handler(ExceptionEncounteredHandler())
sb.add_request_handler(APLUserEventHandler())
sb.add_request_handler(UnhandledIntentHandler())
sb.add_request_handler(NextOrPreviousIntentHandler())
sb.add_request_handler(NextOrPreviousCommandHandler())
sb.add_request_handler(PauseIntentHandler())
sb.add_request_handler(CancelOrStopIntentHandler())
sb.add_request_handler(PauseCommandHandler())
sb.add_request_handler(ResumeIntentHandler())
sb.add_request_handler(StartOverIntentHandler())
sb.add_request_handler(LoopOrShuffleIntentHandler())
sb.add_request_handler(PlaybackStartedHandler())
sb.add_request_handler(PlaybackFinishedHandler())
sb.add_request_handler(PlaybackStoppedHandler())
sb.add_request_handler(PlaybackNearlyFinishedHandler())
sb.add_request_handler(PlaybackFailedHandler())

# Exception handlers
sb.add_exception_handler(CatchAllExceptionHandler())

# Interceptors
sb.add_global_request_interceptor(DeviceContextInterceptor())
sb.add_global_request_interceptor(RequestLogger())
sb.add_global_request_interceptor(LocalizationInterceptor())
sb.add_global_response_interceptor(ResponseLogger())

# AWS Lambda handler
lambda_handler = sb.lambda_handler()
