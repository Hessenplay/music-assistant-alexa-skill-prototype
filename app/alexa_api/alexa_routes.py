"""Route definitions for alexa_api (alexa_routes)."""

import os
import json
from pathlib import Path
from flask import jsonify, request
from shared_store import store


def register_routes(bp):
    @bp.route('/push-url', methods=['POST'])
    def push_url():
        data = request.get_json(silent=True) or {}
        if not isinstance(data, dict):
            return jsonify({'error': 'Invalid payload'}), 400
        stream_url = data.get('streamUrl')
        if not isinstance(stream_url, str) or not stream_url:
            return jsonify({'error': 'Missing required fields'}), 400

        player_id = data.get('player_id')
        if player_id is not None and (not isinstance(player_id, str) or not player_id or len(player_id) > 256):
            return jsonify({'error': 'Invalid player ID'}), 400
        store.publish_alexa({
            'player_id': player_id,
            'streamUrl': stream_url,
            'title': data.get('title'),
            'secondary': data.get('secondary'),
            'imageUrl': data.get('imageUrl'),
        })
        return jsonify({'status': 'ok'})

    @bp.route('/latest-url', methods=['GET'])
    def latest_url():
        player_id = request.args.get("player_id")
        if player_id is not None and (not player_id or len(player_id) > 256):
            return jsonify({"error": "Invalid player ID"}), 400
        snapshot = store.select_alexa(player_id) if player_id is not None else store.latest_alexa()
        if not snapshot:
            return jsonify({'error': 'Check skill invocations and skill logs.  If there are no invocations, you have made a configuration error'}), 404
        return jsonify(snapshot)
    
    @bp.route('/intents', methods=['GET'])
    def intents():
        locale = os.environ.get('LOCALE', 'en-US')
        intents_file = Path(__file__).parent.parent / 'models' / 'built-in' / f'{locale}.json'
        try:
            with open(intents_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
                language_model = data.get('interactionModel', {}).get('languageModel', {})
                invocation_name = language_model.get('invocationName')
                intent_list = language_model.get('intents', [])
                intents_with_utterances = [
                    {
                        'intent': intent.get('intent'),
                        'utterances': intent.get('utterances', [])
                    }
                    for intent in intent_list if intent.get('intent')
                ]
                return jsonify({
                    'locale': locale,
                    'invocationName': invocation_name,
                    'intents': intents_with_utterances
                })
        except FileNotFoundError:
            return jsonify({
                'error': f'Intents file for locale {locale} not found',
                'locale': locale,
                'invocationName': None,
                'intents': []
            }), 404
        except Exception as e:
            return jsonify({
                'error': f'Error loading intents: {str(e)}',
                'locale': locale,
                'invocationName': None,
                'intents': []
            }), 500
