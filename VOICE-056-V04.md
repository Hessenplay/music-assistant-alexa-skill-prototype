# 0.0.56-beta — V04 voice playback integration

## Current implementation
- Typed play (song, album, artist, playlist, radio, podcast) starts an unambiguous exact match automatically on an individual speaker. Generic search always asks for selection. A group target always requires a numbered confirmation, even for one exact match.
- At most five distinguishable results; stable numbering, spoken artist/version/media type/provider, no silent fuzzy substitution. A result list at the API limit is rejected as potentially truncated. A provider returning incomplete results below the limit cannot be detected by the current global search contract.
- Selection is scoped to the paired physical device, Alexa session, original active group owner and members; timeout 90 seconds; one-shot consumption. Re-check live MA topology and active queue before dispatch. Invalid choice is reprompted; cancellation, session expiry, mapping or group change do not dispatch a different URI.
- Explicit replace only, no automatic retry after uncertain dispatch. The built-in CancelIntent cancels conversation rather than stopping transport; StopIntent remains transport control. Typed search model samples now use explicit play verbs; generic search never immediately changes playback.
- A successful command means MA accepted a playback request, not that audible output has been verified.

## Open limitations
- The active queue and membership checks are not atomic with the MA server's mutation; topology can still change in the final network interval.
- Per-device concurrent requests fail closed; concurrent independent commands against the same group are not globally serialized. A session-ended event during an in-flight search is not an atomic cancellation of the MA request.
- Dialogue and replay claims are process-local; no survival across restart. The 90-second application timeout does not extend Alexa's own session lifetime.
- V05 explicit spoken provider/creator syntax and safe exact provider mapping, V06 explicit room selection, podcast-episode traversal, V07 repeat/named/refine follow-ups, V08 richer error handling remain open.
- No SMAPI upload/build, physical Alexa utterance test or production deployment. V04 is on the isolated 0.0.56 feature branch; 0.0.55 candidate remains separate.
