# 0.0.56-beta — V09 integration review and release gates

## Completed
- Named active groups via "in der Gruppe <name>" / "in group <name>". Only already-active groups with at least two paired physical members; no static membership, no automatic group construction or splitting.
- Optional Home Assistant app option VOICE_TARGET_ALIASES, JSON object mapping spoken names to MA player IDs (e.g. {"Badezimmer":"actual-ma-id","Erdgeschoss":"actual-group-id"}). Exact names and aliases, collisions fail closed, no implicit aliases from HA areas. Invalid configuration disables explicit target resolution.
- Process-local atomic admission of overlapping voice-play scopes (owner plus members), non-overlapping rooms independent. Uncertain dispatch quarantines overlapping scope for 15 seconds. Does not cover external MA clients or legacy transport commands, nor eliminate the server-side topology race.
- Candidate version metadata 0.0.56-beta; build-only CI with no publication.
- Strict explicit provider requirement carried in candidate; read-only search remains available but playback blocked until MA supports enforceable binding. No silent fallback.

## Verified upstream source review
MA server 2.10.15:
- music_assistant/controllers/music/media/base.py, MediaController.get: provider IDs can resolve to existing merged library items.
- music_assistant/controllers/streams/audio.py, StreamsAudio._get_stream_details and _get_streamdetail_candidates: provider filters are preferences, candidate order can widen to other mappings.
- StreamsAudio._get_audio_buffer: source-slot exhaustion can reselect mappings and _discover_alternative_provider_mappings can discover new providers.
- Passing a provider-specific URI, reducing mappings at the bridge, or configuring a preferred provider alone cannot guarantee playback by that provider.

## Next server patch (strict provider contract; not implemented)
1. Add an explicit server capability/version and authenticated command/API field for required provider domain or exact instance. No global setting change.
2. Persist restriction per queue item through album/playlist/podcast expansion, queue serialization and restoration. Explicitly define behavior for multi-account and non-music sources.
3. Enforce at cached streamdetails reuse, candidate selection, buffer capacity reselection, on-demand provider discovery, and all other stream-resolution paths. Never cross the required provider boundary. Preserve ordinary fallback for unrestricted playback.
4. Typed failure when no matching provider is available or its slots are saturated; no silent replacement or retry storm. Ensure no partial queue mutation for invalid requests.
5. Bridge must discover and validate capability before dispatch and pass required provider, then validate actual stream provider in diagnostics. Do not unlock on version string alone.
6. Source hash checks, regression tests with two providers, same track available via both, saturated requested provider, album expansion, resume/seek, restart, independent rooms. Preserve 0.0.55 candidate separately.

## V10 acceptance
- 0.0.55-beta playback acceptance first (see PLAYBACK-055-BLOCK05-06-STAGING.md). No production publication from this branch.
- DE/EN Alexa interaction models need actual Amazon SMAPI validation and physical Echo testing. Preserve existing skill ID, endpoint, invocation and transport intent behavior; export current development models first, do not overwrite live stage. Use verified existing ASK CLI credentials on the user's own environment.
- Test P01 exact play, P02 duplicate titles, P03 numbered selection, P04 named live version, P05 repeat/cancel, P06 provider refinement, P07 room alias and duplicate names, P08 named active group, P09 simultaneous disjoint rooms, P10 overlapping group commands, P11 mapping/group changes, P12 timeout before/after dispatch, P13 parent podcast/episode, P14 provider lock and saturation, P15 rollback.
- CI mocks are not physical playback evidence. Application dialogue state/leases are process-local. Initial in-flight search/session end, delayed distinct requests and topology changes between validation and dispatch remain open.
