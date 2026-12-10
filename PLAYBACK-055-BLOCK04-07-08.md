# 0.0.55-beta B04/B07/B08 — development handoff (2026-12-10)

## Implemented
- B04: MA and Alexa snapshots can be queried by exact physical player using `?player_id=`. The unqualified APIs remain compatibility/diagnostic views, not playback routing. Receiver metadata publication is conditional on the MA snapshot version observed by the request. An old request cannot publish its metadata after that player receives a new MA snapshot. Per-player retention is bounded. The ledger records the player on AudioPlayer directive issue.
- B07: devices UI offers the live physical Alexa catalog, excludes already assigned choices, shows pairing status and last MA stream title, retains mappings during catalog failure, and requires explicit unpair. Unknown devices must use the spoken pairing code. One-to-one mapping validation remains server-side.
- B08: concurrent request-context and stream tests, group transition/version checks, expiry and authenticated HTTP/device management regression tests. Bridge CI passed at 6b7516a; independent p2 diagnostic patch CI passed at 08e7b97. PR #1 merged only into this development branch. Both suites now trigger on this branch.

## Release gate — not yet a release
- Verify both CI suites on the same final commit, including upstream hash checks and patch application. No automatic production deploy.
- B05: on a staged installation, correlate actual first audible audio with source PCM and Alexa offsets. Explicit seek/resume must be applied once; cold starts must not skip the beginning. Record source stall, HTTP 429 and recovery outcomes separately.
- Physical Echo matrix: pair two devices; play radio in one room while Spotify plays on another; change track in one without affecting the other; group start, join/leave, pause/resume, next/previous, return to separate playback. Check actual audio, metadata, callback tokens, queue ownership and absence of transport loops. Test catalog outage and restart/persistence.
- MA upstream pushes have no trusted monotonically ordered generation identifier. Locally assigned versions protect against old request publication, not an out-of-order upstream push or a delayed directive already dispatched. Group source recovery, receiver-specific audio proof and automatic identity mapping remain open. No promise of unrestricted concurrent Spotify streams.
- Confirm actual MA 2.11.0 availability and fixes before considering rebase. No blind version update.
- Capture backup and rollback procedure for both add-ons; do not touch Alexa Media Player or alarms. Existing production installation remains unchanged. Do not tag 0.0.55-beta until the live acceptance matrix is green.
