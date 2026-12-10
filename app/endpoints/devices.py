from flask import Blueprint, Response, current_app, request, redirect
from markupsafe import escape
from pathlib import Path
from datetime import datetime

from skill import device_mapping, ma_control
from pairing_challenges import challenges
from ha_ingress import browser_path
from shared_store import store

devices_bp = Blueprint('devices_bp', __name__)


def _extract_device_id(payload):
    try:
        return (
            payload.get('context', {})
            .get('System', {})
            .get('device', {})
            .get('deviceId')
        )
    except Exception:
        return None


def _extract_intent_name(payload):
    try:
        req = payload.get('request', {})
        intent = req.get('intent')
        if isinstance(intent, dict):
            return intent.get('name')
        return req.get('type')
    except Exception:
        return None


def _seen_devices():
    """Return {device_id: {'last_seen': ts, 'last_request': name}} from intent logs."""
    intent_logs = current_app.config.get('INTENT_LOGS', [])
    seen = {}
    for entry in intent_logs:
        payload = entry.get('incoming')
        if not isinstance(payload, dict):
            continue
        device_id = _extract_device_id(payload)
        if not device_id:
            continue
        ts = entry.get('ts')
        name = _extract_intent_name(payload)
        prev = seen.get(device_id)
        if prev is None or (ts and (prev.get('last_seen') or 0) <= ts):
            seen[device_id] = {'last_seen': ts, 'last_request': name}
    return seen


def _format_ts(ts):
    if not ts:
        return '(unknown)'
    try:
        return datetime.fromtimestamp(float(ts)).strftime('%H:%M:%S %Y-%m-%d')
    except Exception:
        return str(ts)


@devices_bp.route('/devices', methods=['GET'])
def devices_page():
    mapping = device_mapping.load_mapping()
    seen = _seen_devices()
    catalog = ma_control.physical_alexa_catalog()
    options = ''.join(f'<option value="{escape(pid)}">{escape(name)} ({escape(pid)})</option>'
                      for pid, name in sorted((catalog or {}).items(), key=lambda item: item[1].casefold()))
    pairing = (f'''<form method="POST" action="devices/pair"><label>Spoken pairing code: <input name="code" inputmode="numeric" pattern="[0-9]{{6}}" maxlength="6" required></label>
    <label>Physical player: <select name="player_id" required><option value="">Select Echo</option>{options}</select></label>
    <button type="submit">Pair device</button></form>''' if catalog else '<p>MA Alexa player catalog unavailable or empty.</p>')

    all_device_ids = sorted(set(mapping.keys()) | set(seen.keys()),
                             key=lambda d: -(seen.get(d, {}).get('last_seen') or 0))

    rows = []
    for device_id in all_device_ids:
        info = seen.get(device_id, {})
        current_player = mapping.get(device_id, '')
        state = ('Unpaired' if not current_player else 'Re-pair required' if current_player.startswith('ugp_') else
                 'Catalog unavailable' if catalog is None else 'Paired' if current_player in catalog else 'Player missing')
        name = (catalog or {}).get(current_player, current_player)
        candidates = ''.join(f'<option value="{escape(pid)}"{" selected" if pid == current_player else ""}>{escape(label)} ({escape(pid)})</option>'
                             for pid, label in sorted((catalog or {}).items(), key=lambda item: item[1].casefold())
                             if not any(other != device_id and target == pid for other, target in mapping.items()))
        snapshot = store.select_ma(current_player) if current_player else None
        stream = escape(snapshot.get('title') or '(untitled)') if snapshot else 'No recent stream'
        control = (f'<select name="player_id" required><option value="">Select Echo</option>{candidates}</select><button type="submit">Save</button>'
                   if catalog else '<span>Catalog unavailable or empty — mapping retained</span>')
        remove = ('<button type="submit" name="action" value="unpair" formnovalidate>Unpair</button>' if current_player else '')
        rows.append(f"""
        <tr>
            <td><code title="{escape(device_id)}">{escape(device_id[-12:])}</code></td>
            <td>{escape(_format_ts(info.get('last_seen')))}</td>
            <td>{escape(info.get('last_request') or '(not seen this session)')}</td>
            <td>
                <form method="POST" class="mapping-form">
                    <input type="hidden" name="device_id" value="{escape(device_id)}">
                    <p>{escape(state)} — {escape(name or '—')}</p>
                    {control} {remove}
                    <p>Last MA stream: {stream}</p>
                </form>
            </td>
        </tr>""")

    rows_html = '\n'.join(rows) or '<tr><td colspan="4" class="muted">No devices seen yet. Trigger an intent from each Echo, then reload this page.</td></tr>'

    body = f"""
    <p><a href="status">Back to status</a></p>
    <h2>One-time pairing</h2><p>Open the skill on the physical Echo. Enter its spoken code within five minutes and select the correct physical player. A code is single-use.</p>
    {pairing}
    <p class="muted">Alexa does not expose a friendly device name to Custom Skills, only an opaque per-device id.
    Trigger any voice command (e.g. "next") from each Echo you want to control MA from, reload this page,
    then pair each device id with its physical Alexa player_id (the ID shown in MA, e.g. "Studio").
    Do not map to a fixed universal group: MA resolves the active group from its member when processing commands.
    Existing manual mappings remain editable; unpaired devices are not silently assigned.</p>
    <table>
        <thead><tr><th>Device id (last 12 chars)</th><th>Last seen</th><th>Last request</th><th>MA player_id</th></tr></thead>
        <tbody>
        {rows_html}
        </tbody>
    </table>
    """

    try:
        tpl_path = Path(__file__).parent.parent / 'templates' / 'devices.html'
        tpl = tpl_path.read_text()
        tpl = tpl.replace('__DEVICES_BODY__', body)
        return Response(tpl, status=200, mimetype='text/html')
    except Exception:
        html = f"<!doctype html><html><head><meta charset='utf-8'><title>Device Mapping</title></head><body><h1>Device Mapping</h1>{body}</body></html>"
        return Response(html, status=200, mimetype='text/html')


@devices_bp.route('/devices', methods=['POST'])
def devices_save():
    device_id = (request.form.get('device_id') or '').strip()
    player_id = (request.form.get('player_id') or '').strip()
    if not device_id:
        return Response('Missing device ID', status=400)
    if device_id not in device_mapping.load_mapping() and device_id not in _seen_devices():
        return Response('Unknown Echo; use the spoken pairing code', status=404)
    if request.form.get('action') == 'unpair':
        player_id = ''
    elif not player_id:
        return Response('Select a physical player or explicitly unpair', status=400)
    if player_id:
        catalog = ma_control.physical_alexa_catalog()
        if catalog is None:
            return Response('Player catalog unavailable', status=503)
        if player_id not in catalog or not device_mapping.bind_physical_player(device_id, player_id):
            return Response('Invalid or already paired physical player', status=409)
    elif not device_mapping.set_player_for_device(device_id, None):
        return Response('Mapping could not be removed', status=500)
    return redirect(browser_path(request.headers.get('X-Ingress-Path'), '/devices'))


@devices_bp.route('/devices/pair', methods=['POST'])
def devices_pair():
    code = (request.form.get('code') or '').strip()
    player_id = (request.form.get('player_id') or '').strip()
    catalog = ma_control.physical_alexa_catalog()
    if catalog is None:
        return Response('Player catalog unavailable', status=503)
    if player_id not in catalog:
        return Response('Invalid physical player', status=400)
    if not challenges.redeem(code, player_id, device_mapping.bind_physical_player):
        return Response('Invalid/expired pairing code or player already paired', status=409)
    return redirect(browser_path(request.headers.get('X-Ingress-Path'), '/devices'))
