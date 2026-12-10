"""Authenticated MA API: sign audio before publication, isolate player state."""
import os
from urllib.parse import urlsplit
from flask import jsonify, request
from shared_store import store, stream_player_id
from audio_url import normalize_audio_url
from bridge_registration import authorized_audio_url


def _rewrite_url(url, audio=False):
    if not url:
        return ""
    from skill.util import get_ma_hostname, replace_ip_in_url
    hostname = get_ma_hostname()
    rewritten = replace_ip_in_url(url, hostname)
    if os.environ.get("USE_NABU_CASA", "").lower() == "true":
        if urlsplit(rewritten).scheme != "https":
            raise ValueError("HTTPS stream required")
        if audio and not authorized_audio_url(rewritten, hostname):
            raise ValueError("Invalid stream capability")
    return rewritten


def register_routes(bp):
    @bp.route('/push-url', methods=['POST'])
    def push_url():
        data = request.get_json(silent=True) or {}
        if not isinstance(data, dict):
            return jsonify({'error': 'Invalid payload'}), 400
        raw = data.get('streamUrl')
        if not isinstance(raw, str) or not raw:
            return jsonify({'error': 'Missing required fields'}), 400
        try:
            stream_url = _rewrite_url(normalize_audio_url(raw), audio=True)
            derived = stream_player_id(raw)
            explicit = data.get("player_id") or data.get("playerId")
            if explicit is not None and (not isinstance(explicit, str) or len(explicit) > 256):
                return jsonify({'error': 'Invalid player ID'}), 400
            if derived and explicit and derived != explicit:
                return jsonify({'error': 'Player ID mismatch'}), 400
        except (ValueError, OSError, TypeError):
            return jsonify({'error': 'Stream authorization failed'}), 503
        try:
            image_url = _rewrite_url(data.get('imageUrl') or "")
        except (ValueError, OSError, TypeError, AttributeError):
            image_url = ""
        snapshot = store.publish_ma({
            'streamUrl': stream_url,
            'title': data.get('title'),
            'artist': data.get('artist'),
            'album': data.get('album'),
            'imageUrl': image_url,
            'player_id': explicit or derived,
        })
        return jsonify({'status': 'ok', 'version': snapshot['version']})

    @bp.route('/latest-url', methods=['GET'])
    def latest_url():
        player_id = request.args.get("player_id")
        if player_id is not None and (not player_id or len(player_id) > 256):
            return jsonify({"error": "Invalid player ID"}), 400
        snapshot = store.select_ma(player_id) if player_id is not None else store.latest_ma()
        if not snapshot:
            return jsonify({'error': 'No URL available'}), 404
        return jsonify(snapshot)
