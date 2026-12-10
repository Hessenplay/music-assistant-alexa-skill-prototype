# Strict provider binding — SP03/SP05 finite collections and persistence increment

## Implemented
- Experimental contract 1, ready=false. Added album, playlist and podcast parent media types to supported experimental list. Direct provider URI required; no merged library lookup for strict requests. Resolve the specific provider object, check domain, instance/domain URI identity, available state and requesting user's provider filter. Fetch the exact parent item and require its own available matching mapping.
- Fetch album tracks from that provider edition, sort by disc/track; playlist pages in provider order, retain duplicates; podcast episodes in provider position order, restore resume semantics with narrowed mappings. Bounded collection size (5000, playlist max 500 pages), no dynamic station, artist expansion, start_item or alternate sort in this increment. A known missing/unavailable/unsupported member rejects the batch before replacing queue content. Cannot detect a provider silently omitting items or returning a prematurely empty page.
- Copy media objects before narrowing mappings to the exact selected provider instance; attach domain and instance markers to every queue item before enqueue. Skip library track hydration for strict items (may lose some library artwork/metadata enhancements). Existing domain-only experimental items retain earlier behavior; new strict items additionally lock the instance.
- Stream details and buffer candidate guards require the same domain and instance, including cached and resolved details. No automatic alternative discovery. This is per-item, not a global provider preference.
- Do not automatically refill strict queue tails; a refill started before the strict replacement is checked again before insertion. No global autoplay configuration change. Explicit later queue edits remain ordinary MA operations; not a whole-session restriction. Concurrent external edits and dynamic-mode transitions remain to be tested.
- Upstream QueueItem and PlayerQueueData cache preserve extra_attributes, and transfer uses the existing item objects. Actual installed model JSON cache smoke is added to experimental image CI. A real MA restart, transfer, seek and audio playback have not been tested.

## Validation
- Previous exp1 image build 48613471510 completed successfully.
- Code commit 891d00a5b86f47905b906fa0bb12c84f5327e43d: 34/34 source-based MA patch tests passed, including 8 new finite collection tests (CI 48614341587). Subsequent sibling-account test and real model cache smoke are added and await final runs.
- Initial intermediate CI failed because old mock enum/marker fixtures no longer matched the new contract; corrected without weakening guards.
- No production publication, installation, or Alexa skill update. Bridge capability remains fail-closed.
- Remaining SP05/SP06/SP07: actual runtime tests, capability handshake, authenticated bridge dispatch, direct-stream and cache/transfer audit, provider saturation and concurrent queue operations. Do not mark ready until these gates pass.
