# p2 recovery and flow diagnostics

The original 2.10.15-p1 production image is not changed. The development build remains based on the official 2.10.15 image. The p2 recovery patch affects only automatic lost-flow recovery of direct Alexa music tracks; it may replay an already heard portion rather than lose the beginning. Explicit resume and seek, podcasts, radio, other providers and group queues retain upstream behavior.

The additional diagnostic patch logs queue/item IDs, raw seek position, wait to the first PCM chunk, and partial/empty-source failures. PCM supplied to the flow generator is not evidence that the speaker played it. The diagnostics cover both direct and universal group flow generation but not receiver-specific group delivery. No raw stream URLs or credentials are included in new diagnostic messages.

Upstream audio.py continues to skip failed items in the flow generator. Changing this without coordinated queue/session state could create repeated failures or mark the wrong item played. No timeout or rate-limit bypass has been introduced. UGP has its own HTTP delivery path and the direct lost-flow restart hook must not be blindly applied to one group member.

Acceptance: validate strict source hashes and both patch diffs; controlled tests of zero PCM, partial PCM, explicit pause/seek, stop/next races, two independent rooms and groups; compare with expected upstream Soloist fixes in 2.11.0. No deployment until verification.
