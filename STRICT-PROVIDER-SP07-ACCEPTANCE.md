# 0.0.56-beta / MA 2.10.15-p3 — SP07 acceptance freeze

Status: candidate only; strict capability remains ready=false. Do not publish or activate Alexa development or live models from this branch yet.

## Automated acceptance
- Bridge candidate build 48615305130 and prior MA image 48615477865 succeeded.
- Installed MA model cache roundtrip preserves provider domain, instance, item and user. This does not demonstrate audio after restart.
- Domain-only URI now requires one eligible available provider account; an explicit instance never falls back to another account. Strict source resolution errors propagate rather than being silently skipped.
- New black-box CI smoke boots a fresh isolated MA server (internal network, no host ports, no production data, random ephemeral admin password). Verifies unauthenticated request rejection, authenticated capability registration, experimental mutation rejection and reauthentication after process restart. No real providers or speakers. The first run 48616033542 built and passed cache test, then failed at runtime startup with exit 137. The HA migration entrypoint requires a backup for fresh installs; retry uses official upstream entrypoint in safe mode and captures diagnostics. Root cause of exit 137 not confirmed; no bypass of production migration is introduced.
- Source-based tests and mocked ready=true paths cannot release provider binding. Real stream routing and authorization acceptance are still required.

## Physical staging matrix
| ID | Test | Acceptance |
|---|---|---|
| A01 | MA 2.10.15-p2 and bridge 0.0.55 on isolated or scheduled maintenance setup | Playback acceptance from PLAYBACK-055-BLOCK05-06-STAGING.md, restore verified |
| A02 | Fresh p3 test MA, two independent providers, paired disposable players | No production skill registration, no live device conflicts |
| A03 | Strict title available at two providers | Only selected provider/instance supplies actual stream |
| A04 | Same provider domain with two eligible accounts | Ambiguous domain-only request rejected; explicit instance never substituted |
| A05 | Selected provider at stream capacity | Typed capacity failure or bounded wait; no alternate provider; no retry storm |
| A06 | Album and playlist expansion, duplicates and unavailable member | Preserve intended edition/order, reject known invalid batch before replacing contents |
| A07 | Podcast episode resume and next item | Correct offset and instance; no unbound automatic continuation |
| A08 | Pause/seek/next/repeat and process restart | Strict markers remain; actual stream source matches |
| A09 | Queue transfer/group topology change | No wrong-target playback; verify persistent item markers |
| A10 | Parallel independent rooms; overlapping group mutations | Independent playback works; overlap rejected or explicitly serialized |
| A11 | MA permissions and capability downgrade | Unauthorized command and incompatible server rejected; no legacy fallback |
| A12 | Alexa German/English model build, utterance capture and follow-ups | Actual Echo development stage, no live stage change until accepted |
| A13 | Restore original configuration | Verified rollback; no shared Alexa registration or duplicate player collisions |

## Release gates
0.0.55 practical playback acceptance precedes 0.0.56. Use the existing backup only after verifying availability and restore procedure; create fresh backup before any production change. A separate disposable account/provider test installation is needed for A02–A11. A production token or provider credentials must not be sent to GitHub CI. Use local secured environment for physical tests. Do not turn ready=true without evidence for the supported media types; no publishing on passing compile/build alone. Current HA production unchanged.
