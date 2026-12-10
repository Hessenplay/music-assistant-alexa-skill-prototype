# Release roadmap — Alexa bridge

Accepted direction, 2026-12-10. No production deployment by this planning change.

## 0.0.55-beta — Playback integrity and multiroom (release blockers)

- P0: Investigate audible gaps, tracks starting midway, skipped beginnings, unexpected offsets and silent playback. Do not equate AudioPlayer.PlaybackStarted or a successful HEAD request with audible PCM.
- Evidence from MA 2.10.15-p1 on 2026-12-10: source stalls at 17:40:30, 17:44:18, 17:48:05; 30 s zero audio buffered at 17:44:48; Alexa PlaybackFailed at 17:40:55 and 17:44:32. Spotify HTTP 429 and Amazon HTTP 429 are separately observed. Exact missing initial audio/offset cause remains unverified.
- Upstream reports https://github.com/music-assistant/support/issues/7341 (20 s silence after near-end Soloist stall) and https://github.com/music-assistant/support/issues/7334 (zero audio buffer). Maintainer expects fixes in MA 2.11.0, scheduled Dec 16, 2026; verify release availability and actual behavior, not assume a fix. Rebase the minimal Alexa command patch against the reviewed release (source hash checks, regression tests, backup/rollback), no blind beta upgrade.
- Correlate queue item, stream generation, first actual audio, requested seek, AudioPlayer offsets and callback timing, without logging credentials or signed URLs. Check MA's elapsed time initialization, Flow mode track boundaries, decoder/source stall and resume offset reuse. Fresh track starts must use zero offset; explicit seek/resume must retain the intended position exactly once (avoid double seek). Preserve valid reconnect semantics. Verify actual audible start with controlled test audio.
- Handle source stalls as buffering/failure, not silently successful playback; no unintended skipping/replacement, unbounded retry or retry storm. Respect provider backoff. Assess recovery and track prebuffering with MA upstream fixes; do not bypass limits or reintroduce recursive callbacks.
- Automatic durable physical-device mapping with validated correlation, fail closed when ambiguous. Replace static group mapping with live active queue/group resolution. Test single player, group, group membership transitions, simultaneous independent radio and Spotify streams. Keep requests, tokens, state and metadata isolated by playback target/generation. Respect Spotify account concurrency.
- Preserve alarm configuration and Alexa Media Player. No invasive modifications to unrelated HA integrations.

Acceptance: repeat consecutive Spotify track transitions, cold starts, pause/resume, next/previous, radio-to-Spotify, group/individual switching, concurrent Spotify+radio. Record command-to-first-audio, unexpected silence duration and offset; require no lost beginnings or unexplained skips in controlled successful-source tests. Distinguish upstream outages from bridge regressions. Real Echo tests mandatory; report any unresolved failure.

## 0.0.56-beta — Deterministic voice search and numbered choices

Search tracks, artists, albums, playlists, podcasts/episodes, radio, provider selection. Typed slots and explicit actions. Ambiguous results require numbered or named choice; do not guess. Separate bounded dialogs per physical device/session, stable candidate identities, expiry/cancel/retry. Do not mutate queue until choice is confirmed. No additional AI model. Test ambiguous title across artists, versions and media types, provider timeouts, concurrent dialogues and no matches. Amazon custom skill invocation/slot behavior must be validated on physical devices.

## 0.0.57-beta — Queue and dialogue controls

Explicit replace, play next, append, only selected track, album order, shuffle/repeat, remove/add rooms, transfer playback, queue inspection and confirmation for destructive/ambiguous actions. Configurable confirmation policy; strict by default, no silent substitutes or autoplay recommendations unless requested.

## 0.0.58-beta — Dashboard and device management

Player selector, physical mappings, group status, stream health, pending dialogue, diagnostics, configurable decision policy. No exposed credentials or raw signed URLs.

## 0.1.0 — Stable

Integration/CI regression tests, real Alexa multiroom and provider tests, documented upgrades and rollback, security and compatibility review. No claims of completed work from this roadmap.
