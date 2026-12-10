# Live acceptance follow-up — 2026-12-10, 19:54–19:57 CET

## Environment
- After VM disk expansion: 62.3 GB total, 28.8 GB used, no HA repair warning. Bridge manual boot was restarted, installed versions unchanged 0.0.55-beta and MA 2.10.15-p2.
- User configured MA API URL/token and restarted bridge. Authenticated MA HTTP players/all returned nine registered players, providers endpoint confirmed Alexa and Spotify available. Bridge websocket authenticated (19:54:00 and subsequent requests). Credentials not included here.

## Evidence
- 19:54:42 Max Bad radio, Alexa PlaybackStarted: requested=0ms reported=0ms, directive-to-callback 1215ms. 19:55:06 flow start requested=0ms reported=0ms, 1658ms. Actual audible first sample not verified.
- Parallel states confirmed: Max Bad FFH radio, Max's Alexa Rain For Christmas; later queue stream providers builtin and Spotify respectively. Both playing independently at 19:56:39 state observation.
- 19:55:40–41 pause command via real Echo Max Bad: forwarded once, returning intent classified echo. MA Bad paused while bedroom remained playing. P07 partial pass.
- 19:55:56 "weiter" recognized as PlayAudio, not ResumeIntent; Alexa started but MA still paused, state mismatch. 19:56:32 "fortsetzen" correctly recognized as ResumeIntent; returning intent echo, Alexa started at 0ms, MA playing confirmed. Original forward timed out after 3s, so not an unqualified resume pass.
- 19:56:44 stop intent, uncertain outcome after timeout; callback stopped, later MA Bad idle while bedroom still playing.
- Spotify and Amazon rate limiting observed separately. MA logs 19:56:29–19:57:14 playback lock timeout (30s, proceeding without lock) on Max Bad, Amazon Too Many Requests retry/backoff up to 32s. Earlier p2 flow diagnostic at 19:51:27 reports source stalled, no audio 20s, queue episode seek 64s/PCM 46s; next item flow ready seek 0, wait 0.673s. Not a clean stability pass. Avoid further active repeated commands during rate-limit episode. No user queue replacement for subsequent tests.
- Device management incorrectly reports three mapped players missing. Root cause: pinned SDK connect() does not load client.providers/client.players.players; start_listening() does. On this acceptance branch fix live catalog through explicit providers and players/all RPC, with two regression tests. Production remains 0.0.55-beta unchanged; hotfix pending CI 48622294848. Amazon groups represented as type player may require additional identity checks. 056 strict search adapter also needs audit for cached provider reads.
- Future work: trace actual provider rate-limit/backoff and lock ownership; avoid unbounded retries, handle "weiter" intent routing without treating MA-originated PlayAudio as resume; do not extend timeout blindly. Check physical first audible marker, controlled track transitions, actual group membership, and rollback separately.
