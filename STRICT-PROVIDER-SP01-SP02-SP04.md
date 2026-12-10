# Strict provider binding — SP01/SP02/SP04 experimental increment

## Verified scope
- Base: Music Assistant 2.10.15, combined with p2 recovery and flow diagnostics. Source hashes for the queue controller, queue loader and streams/audio.py must match pinned upstream before any patch output is written.
- Authenticated API capability player_queues/strict_provider_capabilities advertises contract 1, mode provider_domain, ready=false; bridge stays fail-closed. Existing play_media API has optional required_provider. This is experimental and must not be deployed.
- First increment: one direct track, radio or podcast episode URI, explicit REPLACE only. Containers, lists, dynamic sources, radio_mode and start_item are rejected. Validate resolved single item and available mapping before queue contents are changed; store provider domain in QueueItem.extra_attributes. Upstream QueueItem.to_cache/from_cache includes this field, but full restoration has not yet been tested.
- Stream details are filtered by mapping AND actual provider domain. Cached/returned wrong-provider details are rejected. Buffer reselection considers same-domain providers only; cross-provider discovery is disabled on marked items. Same-domain accounts are not distinguished.
- No global provider settings changed. Unmarked queue items keep upstream fallback.
- Initial CI anchor mismatch failed closed; fixed exact multiline API decorator, preserving impersonation. Run 48613303296 passed 26 tests, including 10 new strict-provider tests. Rendered unified diff checked against clean upstream. Experimental image build uses 2.10.15-p3-exp1 label; HA app config remains p2 on this isolated branch and is not published.

## Open release gates
1. Test actual MA runtime with paired providers, same track available via both, provider saturation, mismatching cached stream, resume and seek, transfer and cache restart. Inspect all alternative buffer/direct stream and queue item hydration paths.
2. Enforce restrictions across album/playlist/podcast expansion without silently dropping unavailable items or changing selected editions. Inspect autoplay/refill, dynamic queues, and restored/transfer items; define explicitly whether subsequently generated items inherit restriction. Do not promise whole-session lock until tested.
3. Validate provider-domain vs exact-instance contract and permission/impersonation behavior; test no partial queue mutation, announcement state and cancellation. The current patch uses existing authenticated command and normal resolution; no new authorization bypass is intended.
4. Only after runtime evidence, advertise ready=true for verified supported types; update the bridge to require capability and send explicit provider, and expose typed failure/diagnostics. Retain fail-closed behavior with unpatched or incompatible MA.
5. Keep candidate builds and production separate. The 0.0.55 and 0.0.56 live acceptance steps remain mandatory. No production deployment or SMAPI changes.
