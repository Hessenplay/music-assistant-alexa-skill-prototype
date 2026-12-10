# 0.0.55-beta.1 — Transport latency stabilization

User observation 2026-12-10: playback subjectively much improved, but play/pause and synchronization to MA UI still slow.

## Live evidence (19:54–19:58 CET)
- Alexa directive-to-PlaybackStarted 1215, 1658, 3120, 3151, 1229, 1977 ms. These are not end-to-end voice/UI latency or proof of audible first sample.
- Bridge transport timeout 3 seconds, observed uncertain outcomes on resume and stop. Pause at 19:55:40 forwarded, callback classified echo, other room continued playing.
- MA players controller reports 30-second playback-lock acquisition timeout, proceeds without lock; repeated on Max Bad and Max's Alexa.
- Amazon alexapy retries 1/2/4/8/16/32 s on TooManyRequests. Spotify rate limiting and 20-second source stalls are separate failure paths. Do not equate any single timeout with observed total delay.
- Upstream exact 2.10.15 Alexa provider __init__.py blob 57f007fe9ae4eb314c39a5587420e71469907cfc: play/pause/stop await api.run_custom before changing _attr_playback_state and update_state. Bridge forwards Alexa-originated intent to MA, which may send a second Amazon command back to the same speaker. This roundtrip is an architectural source of avoidable latency. Exact lock ownership and event ordering still need tracing.
- Queue pause stores resume position and schedules stop after 30 seconds if still paused. Preserve intentional queue semantics; distinguish scheduled stop from stuck playback lock.

## Proposed work
T01: catalog fix already implemented on acceptance/055-live, 71 tests passed (48622294848); not deployed.
T02: correlate command ID, origin, physical player, queue owner, stream generation, MA acceptance, Alexa callback, state event emission; measure monotonic timings per service and do not compare unsynchronized clocks as exact.
T03: authenticated explicit Alexa-originated transport protocol. Do not send another run_custom to the initiating device for a local pause/stop already handled by Alexa. Preserve queue semantics, source identity, group rules, permission checks; distinguish request accepted, pending and observed state. Never spoof confirmation or ignore stale callbacks.
T04: callback-driven reconciliation for current generation only, idempotent and bounded, no stale state overwrite. Flow/radio resume may require fresh stream, not stale offset. For group actions other members still require appropriate commands; no global bypass of player locks.
T05: bounded per-target command admission and rate-limit-aware handling for MA-originated commands, no retry storm or blind timeout increase. Trace and address lock holder; do not remove locks.
T06: disambiguate 'weiter' recognized as PlayAudio in real interaction model; preserve MA-originated launch path, explicit resume phrase, existing registered skill.
T07: acceptance: local pause request-to-response target <1 s; MA confirmed state target <2 s under healthy conditions; resume first audible audio target 2–3 s where stream ready; no false UI success, no duplicate cloud action, no lost queue resume position, group independence, stale callback and rate-limit tests. These are target metrics, not guarantees. Log p50/p95 for separate timings, compare same workload. No further live stress while provider rate-limits are active.

No new production code deployed in this review. Keep 056 and strict provider p3 separate until 055 transport stabilization verified.
