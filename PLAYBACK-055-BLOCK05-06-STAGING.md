# 0.0.55-beta — B05/B06 staging acceptance

Development increment; production bridge 0.0.54-beta and existing MA installation remain unchanged. No registry push or HA deployment from the build workflow.

## Changes
- The bridge now checks the request's physical target and locally assigned MA snapshot generation immediately before constructing the playback directive, after any HEAD probe. A newer push cannot be interleaved into the short local directive construction. The lock does not include the HEAD request. This does not cancel a response already handed to Alexa, order MA's upstream HTTP pushes, or prove audible PCM.
- Receiver-side stopped offsets are valid only for the same finite single stream, same physical player and same local snapshot generation. Flow, UGP and source routes still start with receiver offset zero. New MA generations always start with receiver offset zero unless MA owns the requested source seek.
- Hardware Play uses the same MA resume routing as the voice intent; no direct group replay. Verified Alexa request IDs are claimed for 150 seconds in a bounded in-memory registry before queue or transport commands. Exact duplicate IDs cannot mutate the MA queue twice even after an uncertain timeout. Distinct utterances remain distinct except for the existing heuristic transport-echo guard. No permanent exactly-once guarantee across restart or after TTL.
- New regression tests cover a new push during HEAD, valid generation and metadata, same-URL generation replacement, duplicate Next, and hardware Play/group behavior.

## Build and installation gates
1. Record immutable commit SHA; require bridge CI, MA patch CI and both amd64 container build jobs green. Build-only workflow neither publishes images nor deploys. arm64 has not been built by this workflow.
2. Before any live test, make and verify a restorable HA backup of the existing bridge add-on data and patched MA add-on data. Record current versions, skill registration, active Nabu Casa relay, MA API configuration, and physical device mappings. Never put credentials in the evidence record.
3. Do not start a second bridge against the same skill registration or bind a second MA instance to production ports. A controlled maintenance window or isolated staging HA with a separate skill registration is required. No changes to Alexa Media Player or alarms. Do not update MA to an unverified upstream release.
4. Only after explicit installation authorization: deploy the exact reviewed candidate, retaining an independent rollback to the current installed versions. Validate startup, MA catalog, physical pairings, authentication and relay before playback. No live upgrade has occurred.

## Physical verification matrix
Record UTC/local timestamp, target, source type, queue/item ID, intended seek, MA source-ready timing, bridge generation and Alexa callback offsets, first audible audio timestamp and outcome. No capability URLs, pairing codes, access tokens or account identifiers. The first-audible timestamp must come from an observer or a controlled audio recording, not an Alexa callback or a successful HTTP probe.

| ID | Scenario | Acceptance |
|---|---|---|
| P01 | Cold start controlled local audio with audible start marker, 10 trials | No missing beginning; zero receiver offset |
| P02 | 20 successful Spotify track transitions | No unexplained lost starts, skips or silence; record actual gaps |
| P03 | Pause and resume finite track, 5 trials | Same content/position; no double seek; new generation does not inherit receiver offset |
| P04 | Explicit seek then resume, 5 trials | Requested source position applied once |
| P05 | Radio and Spotify simultaneously in separate rooms | Neither stream or metadata replaces the other; no cross-room command |
| P06 | Join/leave group, next, previous, stop and resume | Live queue owner used; no unintended individual or group replacement |
| P07 | Rapid pause/resume and repeated next, voice and hardware | No recursive transport, duplicate dispatch or unrequested skip; document heuristic ambiguity |
| P08 | Controlled zero/partial source PCM, rate-limit or temporary source failure | Bounded behavior; no retry storm; classify upstream failure separately |
| P09 | Restart/temporarily unavailable MA catalog | No guessed device mappings; existing mappings retained |
| P10 | Restore previous add-on versions/data | Original configuration and playback functional |

Proposed measurement thresholds for the controlled local audio: report gaps above 1 second and offset errors above 0.5 seconds; use them as investigation flags rather than claiming universal network or provider performance. No release without actual evidence for each scenario; source failure reproduction may require a controlled source or simulated fixture. Record any unmet gate explicitly.

## Remaining architecture gaps
True origin separation for MA-generated transport echoes, ordered upstream generation IDs, receiver-specific audio proof and actual group lost-flow recovery still need work or live verification. Neither CI nor container build can replace the physical Echo test. No production release tag.
