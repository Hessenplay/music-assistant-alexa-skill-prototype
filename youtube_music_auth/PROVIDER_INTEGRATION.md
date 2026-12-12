# Provider integration: browser session feasibility

## Verified baseline

The native HA-approved managed pairing grants only `ytmusic.status.read`. The client and server are connected over a certificate-validated device channel. A connected client with `provider_setup_required` does not have a configured YouTube Music source.

MA 2.10.15's native YouTube Music setup flow requires `username`, `cookie` (SECURE_STRING) and `po_token_server_url`. It has no browser-session handoff or provider OAuth callback. Its runtime initializes browser authentication headers and a cookie jar for stream resolution. The existing PO token service is not Google account authorization.

## Session reuse

The isolated Firefox profile can be reused for interactive sign-in and playback on the original YouTube Music website. This avoids creating another browser profile or unnecessarily repeating Google login. Do not interpret that browser login as authorization of a separate Music Assistant provider.

The existing manager has no supported Google session delegation interface. The status capability must remain read-only. Do not add a generic provider-write endpoint, browser profile inspection, remote debugging access, or a credential-export API to it.

## First playback test

1. Open YouTube Music in the existing isolated browser and confirm account/Premium and normal web playback.
2. To test MA playback, use the native Music Assistant provider setup with the existing PO token service and the authentication input required by upstream. Keep any credentials inside the protected local setup UI; never put them in logs, tickets, chat or Git.
3. Confirm provider_loaded, then test search and a single track on an intended player.
4. Test Alexa playback only after direct MA playback succeeds.

A browser-only playback check is not an MA playback check. A successful OAuth metadata probe is not a playable provider.

## Open gate

No supported, extension-free automatic browser-to-provider authorization mechanism is available in this upstream version. A separate supported authorization mechanism would be needed to remove the native credential-entry step. Do not promote a candidate as an automatic login solution until this gate and real playback pass.

References:
- https://www.music-assistant.io/music-providers/youtube-music/
- https://github.com/music-assistant/server/blob/2.10.15/music_assistant/providers/ytmusic/setup_flow.py
- https://github.com/yt-dlp/yt-dlp/wiki/Extractors
