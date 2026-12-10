# 0.0.55-beta development block 1 — playback correlation

This commit is a development increment, not a release or live installation. The existing stable Bridge remains untouched.

- Unique opaque AudioPlayer directive tokens replace signed stream URLs as callback IDs.
- The per-device bounded ledger ignores callbacks for replaced directives and records requested/reported offsets and elapsed time to Alexa acknowledgement. This is not a measurement of audible PCM.
- A stopped offset can be reused only for the same finite single route. A reused group, source or flow URL never inherits a receiver offset from an earlier live stream. Explicit seek/resume still needs a controlled integration test.
- MA 2.10.15 already resolves active groups and sync leaders in players/get_active_queue and players/cmd/next, pause and stop. Map each Echo to its own physical Alexa player ID. The group is a live relationship, not an identity. Existing manual mappings are not overwritten.
- Automatic identity pairing remains blocked on a trustworthy correlation mechanism (Alexa opaque ID cannot be inferred merely from a recent stream); no unsafe automatic mapping is introduced.
- Remaining: source first-audio/queue position measurement, explicit MA seek ownership, multi-device command echo suppression, safe pairing, player selector, group and concurrent-source live tests. Spotify upstream issue #7341/#7334 fixes need validation on 2.11.0, when released. Do not equate callback acknowledgement with audible playback.
