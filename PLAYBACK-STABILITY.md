# Playback stability candidate 0.0.54-beta

This branch is not production approved. It retains 0.0.53-beta connectivity changes and adds:

- Device-scoped, bounded in-memory MA stream snapshots for single, flow, source, announcement and UGP member routes. Explicit device mapping is required when multiple recent targets exist; an unmapped single-target invocation is allowed for 120 seconds after publication. No device ID guessing. Streams are not persisted across restarts because MA queue sessions are ephemeral.
- Separate Alexa metadata from MA stream publication. Request-local metadata/APL device state instead of shared mutable state.
- HEAD-only stream validation; no extra GET client or automatic redirects. Error responses include safe machine-readable codes. MP3 group output remains an MA configuration requirement.
- No automatic replay on PlaybackFailed and no re-enqueue of the current URL on PlaybackNearlyFinished; MA owns playback transitions.
- Serialized Supervisor discovery and cache invalidation; safe proxy status codes and minimal response headers.
- Redaction of raw request/response capabilities in stored invocation diagnostics.
- Regression tests and a build gate. Full playback/device mapping and HA restart tests must pass before deployment.

Remaining work: explicit player ID in future MA API, device mapping verification, real concurrent/group audio and track transitions, Spotify/Soloist upstream, Alexa+ account compatibility, dependency lock/audit, long-duration/expiry and rollback tests. No changes to Alexa Media Player or alarm automations.

Additional 0.0.54-beta fixes: bounded recovery registration if Cloud was absent at startup; only the configured Nabu Casa origin and a valid HMAC may be probed or played in Nabu Casa mode; strict API body limits; bounded stream HEAD timeouts and MA control commands; atomic mapping updates; less frequent optional APL refresh. No automated Alexa+ enrollment or changes to alarm entities. APL remains experimental.