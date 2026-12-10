# -*- coding: utf-8 -*-

import datetime
import os
import re
import logging
import urllib.parse
import requests
from pathlib import Path
from stream_security import sign as sign_bridge_stream
from stream_probe import probe_stream
from bridge_registration import get_stream_origin, authorized_audio_url, stream_secret
from shared_store import store
from playback_ledger import ledger
from env_secrets import get_env_secret
from typing import Dict, Optional
from ask_sdk_model import Request, Response
from ask_sdk_model.ui import StandardCard, Image
from ask_sdk_model.interfaces.audioplayer import (
    PlayDirective, PlayBehavior, AudioItem, Stream, AudioItemMetadata,
    StopDirective, ClearQueueDirective, ClearBehavior)
from ask_sdk_model.interfaces import display
from ask_sdk_core.response_helper import ResponseFactory
from ask_sdk_core.handler_input import HandlerInput
from ask_sdk_model.interfaces.alexa.presentation.apl import ExecuteCommandsDirective, ControlMediaCommand, MediaCommandType
from . import data
from .apl import add_apl


def apl_enabled():
    return os.environ.get('ENABLE_APL', 'false').lower() in ('true', '1', 'yes')


def get_resume_offset(device_id, url):
    player_id, version = data.current_target()
    return ledger.resume_offset(device_id, url, player_id=player_id, generation=version)


def get_ma_hostname(raise_on_http_scheme=True):
    if os.environ.get("USE_NABU_CASA", "").lower() == "true":
        return get_stream_origin()
    hostname_raw = os.environ.get('MA_HOSTNAME', '')
    hostname_raw = hostname_raw.strip()
    if len(hostname_raw) >= 2 and ((hostname_raw[0] == hostname_raw[-1] == '"') or (hostname_raw[0] == hostname_raw[-1] == "'")):
        hostname_raw = hostname_raw[1:-1].strip()
    hostname_raw = hostname_raw.strip('"\' ')

    if hostname_raw == '':
        return ''

    hostname_clean = hostname_raw.rstrip('/')
    if hostname_clean.startswith('https://'):
        return hostname_clean
    if hostname_clean.startswith('http://'):
        if raise_on_http_scheme:
            raise ValueError('http_scheme')
        return ''

    return f'https://{hostname_clean}'


def _private_stream_origin(url):
    """True when this URL points at a Music Assistant stream on the local network."""
    parsed = urllib.parse.urlsplit(url)
    host = parsed.hostname or ''
    if not host:
        return False
    if re.match(r'^\d+\.\d+\.\d+\.\d+$', host):
        return True
    if parsed.port == 8097:
        return True
    if '.' not in host or host.endswith('.local'):
        return True
    return False


def replace_ip_in_url(url, hostname):
    if not url:
        return url
    try:
        if hostname and _private_stream_origin(url):
            parsed = urllib.parse.urlsplit(url)
            if os.environ.get("USE_NABU_CASA", "").lower() == "true":
                secret = stream_secret()
                path, query = sign_bridge_stream(secret, urllib.parse.unquote(parsed.path), parsed.query)
                new_url = hostname.rstrip("/") + path + "?" + query
            else:
                new_url = hostname.rstrip('/') + parsed.path
                if parsed.query:
                    new_url += '?' + parsed.query
                if parsed.fragment:
                    new_url += '#' + parsed.fragment
        else:
            new_url = url
    except (re.error, ValueError, OSError):
        if os.environ.get('USE_NABU_CASA', '').lower() == 'true':
            raise ValueError('Unable to authorize Nabu Casa stream') from None
        return url.replace(' ', '%20')
    return new_url.replace(' ', '%20')

def audio_data(request):
    try:
        data.get_latest()
        return data.info
    except Exception:
        return


def push_alexa_metadata(url):
    player_id, version = data.current_target()
    if not player_id or version is None:
        return
    store.publish_alexa({
        'player_id': player_id,
        'ma_version': version,
        'streamUrl': url,
        'title': data.info.get("primaryText"),
        'secondary': data.info.get("secondaryText"),
        'imageUrl': data.info.get("coverImageSource"),
    }, expected_version=version)


def play(url, offset, text, response_builder, supports_apl=False, announce_errors=True, device_id=None):
    player_id, version = data.current_target()
    if supports_apl and apl_enabled():
        if not store.issue_if_current(player_id, version, lambda: add_apl(response_builder)):
            return response_builder.set_should_end_session(True).response
    else:
        try:
            hostname = get_ma_hostname(raise_on_http_scheme=True)
        except ValueError:
            response_builder.speak(
                "The domain uses an unsupported scheme (http). Please check your environment variable MA_HOSTNAME.").set_should_end_session(True)
            return response_builder.response

        if not hostname:
            response_builder.speak(
                "You did not specify a valid hostname. Please check your environment variable MA_HOSTNAME.").set_should_end_session(True)
            return response_builder.response

        try:
            url = replace_ip_in_url(url, hostname)
            if urllib.parse.urlsplit(url).scheme != "https":
                raise ValueError("HTTPS required")
            if os.environ.get("USE_NABU_CASA", "").lower() == "true" and not authorized_audio_url(url, hostname):
                raise ValueError("Invalid stream capability")
        except (ValueError, TypeError, OSError):
            logging.warning("Stream authorization failed")
            if announce_errors:
                response_builder.speak(data.localized(
                    "Der Audiostream konnte nicht autorisiert werden.",
                    "The audio stream could not be authorized.")).set_should_end_session(True)
            return response_builder.response

        skip_validation = os.environ.get('SKIP_URL_VALIDATION', 'false').lower() in ('true', '1', 'yes')
        if not skip_validation:
            ok, status, reason = probe_stream(url)
            if not ok:
                logging.error("Audio probe failed: HTTP %s, reason=%s", status, reason)
                if announce_errors:
                    if reason == "unsupported_codec":
                        message = data.localized(
                            "Das Audioformat wird nicht unterstützt. Wähle MP3 in Music Assistant.",
                            "Unsupported audio format. Select MP3 in Music Assistant.")
                    else:
                        message = data.localized(
                            "Der Audiostream ist zurzeit nicht erreichbar.",
                            "The audio stream is currently unavailable.")
                    response_builder.speak(message).set_should_end_session(True)
                return response_builder.response

        def issue():
            token = ledger.issue(device_id, url, player_id=player_id, offset=offset,
                                 generation=version)
            logging.info("Playback directive trace=%s generation=%s requested_ms=%s",
                         token[:12], version, offset)
            response_builder.add_directive(
                PlayDirective(
                    play_behavior=PlayBehavior.REPLACE_ALL,
                    audio_item=AudioItem(
                        stream=Stream(
                            token=token,
                            url=url,
                            offset_in_milliseconds=offset,
                            expected_previous_token=None
                        )
                    )
                )
            )

        if not store.issue_if_current(player_id, version, issue):
            logging.info("Discarding superseded playback generation=%s", version)
            return response_builder.set_should_end_session(True).response
        response_builder.set_should_end_session(True)

    if text:
        response_builder.speak(text)

    try:
        push_alexa_metadata(url)
    except Exception:
        logging.exception('Error while preparing Alexa API push payload')

    return response_builder.response



def stop(text, response_builder, supports_apl=False):
    response_builder.add_directive(StopDirective())

    if text:
        response_builder.speak(text)

    response_builder.set_should_end_session(True)

    return response_builder.response


def pause(text, response_builder, supports_apl=False, session_new=False):
    if supports_apl and apl_enabled():
        try:
            if session_new:
                try:
                    add_apl(response_builder, start_paused=True)
                except Exception:
                    logging.exception('Failed to re-render APL on session new')
                response_builder.set_should_end_session(False)
            else:
                cmd = ControlMediaCommand(command=MediaCommandType.pause, component_id="videoPlayer")
                response_builder.add_directive(
                    ExecuteCommandsDirective(
                        commands=[cmd],
                        token="playbackToken"
                    )
                ).set_should_end_session(False)
        except Exception:
            logging.exception('Failed to add APL pause command; falling back to Stop')
            response_builder.add_directive(StopDirective())
            response_builder.set_should_end_session(True)
    else:
        response_builder.add_directive(StopDirective())
        response_builder.set_should_end_session(True)

    if text:
        response_builder.speak(text)

    return response_builder.response

def clear(response_builder):
    response_builder.add_directive(ClearQueueDirective(
        clear_behavior=ClearBehavior.CLEAR_ENQUEUED))
    return response_builder.response


def update_apl_metadata(response_builder):
    """Update the APL document with the latest metadata without interrupting playback.

    This function sends ExecuteCommands directives to update only the text and image
    components, avoiding a full document re-render that would restart audio playback.
    This is called in response to UserEvent requests from the APL document.
    """
    if not apl_enabled():
        return
    try:
        # Replace MA-hosted image sources if MA_HOSTNAME is set
        try:
            hostname = get_ma_hostname(raise_on_http_scheme=False)
        except ValueError:
            hostname = ''

        cover_image = data.info.get("coverImageSource", "")
        background_image = data.info.get("backgroundImageSource", "")

        if hostname:
            cover_image = replace_ip_in_url(cover_image, hostname)
            background_image = replace_ip_in_url(background_image, hostname)

        # Build SetValue commands to update individual components
        commands = []

        # Update primary text (song title)
        if data.info.get("primaryText"):
            commands.append({
                "type": "SetValue",
                "componentId": "Audio_PrimaryText",
                "property": "text",
                "value": data.info["primaryText"]
            })

        # Update secondary text (artist/album)
        if data.info.get("secondaryText"):
            commands.append({
                "type": "SetValue",
                "componentId": "Audio_SecondaryText",
                "property": "text",
                "value": data.info["secondaryText"]
            })

        # Update cover image and bound data so conditional rendering refreshes.
        if cover_image:
            commands.append({
                "type": "SetValue",
                "componentId": "AudioPlayerRoot",
                "property": "coverImageSource",
                "value": cover_image
            })
            commands.append({
                "type": "SetValue",
                "componentId": "Audio_CoverArt",
                "property": "imageSource",
                "value": cover_image
            })

        # Update background image and bound data so layouts recompute.
        if background_image:
            commands.append({
                "type": "SetValue",
                "componentId": "AudioPlayerRoot",
                "property": "backgroundImageSource",
                "value": background_image
            })
            commands.append({
                "type": "SetValue",
                "componentId": "AlexaBackground",
                "property": "backgroundImageSource",
                "value": background_image
            })

        # Send ExecuteCommands directive if we have any commands
        if commands:
            response_builder.add_directive(
                ExecuteCommandsDirective(
                    commands=commands,
                    token="playbackToken"
                )
            )
        else:
            logging.warning("No SetValue commands generated - no metadata to update")

    except Exception:
        logging.exception('Error while updating APL metadata')


def schedule_apl_refresh(response_builder, delay_ms=15000):
    """Schedule the next APL metadata refresh via a UserEvent.

    This keeps refreshes alive even if the onMount loop does not repeat.
    """
    if not apl_enabled():
        return
    try:
        commands = [
            {
                "type": "Idle",
                "delay": int(delay_ms)
            },
            {
                "type": "SendEvent",
                "arguments": [
                    "MetadataRefresh",
                    "${refreshTick}"
                ]
            }
        ]

        response_builder.add_directive(
            ExecuteCommandsDirective(
                commands=commands,
                token="playbackToken"
            )
        )
    except Exception:
        logging.exception('Error while scheduling APL refresh')
