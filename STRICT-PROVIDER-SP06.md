# SP06 — Bridge / MA strict provider contract

## Contract
Authenticated read: player_queues/strict_provider_capabilities, contract integer 1, ready boolean, mode provider_domain_and_instance, command player_queues/play_media_strict, explicit supported media types. Any absent, malformed, incompatible, experimental or unauthorized response is non-authorizing. Bridge checks on the search connection and again on the dispatch connection. No cached ready flag. Known provider instance is retained in strict candidate URIs where MA exposes a domain URI but an instance identity. Unknown/domain-only identities remain subject to server resolution; multi-account domain ambiguity still requires runtime review.

Authenticated mutation: player_queues/play_media_strict(queue_id, media, required_provider, contract). Never use the legacy play_media endpoint as fallback. The server verifies readiness and contract, and the optional strict argument on ordinary play_media is also readiness-gated. Unrestricted requests continue using existing client method. On an uncertain strict dispatch, scope cooldown applies; no automatic retry. Group/queue validation is still not atomic with the server mutation. Success means command accepted, not audible playback.

## Validation / release state
- Previous exp1 container/cache run 48614574802 succeeded: actual installed MA models preserve domain, provider instance, queue item and user across JSON serialization. This is not a real process restart.
- Bridge contract tests include unknown/legacy server, ready=false, malformed/wrong version/type, no fallback on failure, target change, correct dedicated command, selected instance URI. Server rendered tests cover both public readiness gates.
- Server capability intentionally ready=false, so strict voice playback remains unavailable on all current builds; mocked ready=true paths are not real playback evidence. No production deployment. 0.0.55 and 0.0.56 remain separate candidates.
- Remaining SP07 / V10: real isolated MA runtime with two provider instances, provider saturation, actual audio/seek/restart/transfer, permissions and queue races; validate capability response via authenticated websocket before enabling; actual Amazon interaction model upload/build and Echo acceptance. Avoid declaring readiness based on mock tests or Docker compilation alone.
