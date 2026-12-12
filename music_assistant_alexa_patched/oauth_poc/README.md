# Native YouTube Music OAuth — feasibility gate

Target: Music Assistant 2.10.15-p2 (upstream 2.10.15, ytmusicapi 1.12.3). This isolated experiment does not modify the live provider, image build or Alexa patch.

## Verified source contract

- Upstream YT Music setup requires username, cookie (SECURE_STRING) and PO token server URL.
- ytmusicapi 1.12.3 supports a user-owned Google OAuth client, device authorization and automatic access-token refresh.
- MA helpers instantiate YTMusic from browser headers; the provider also generates cookie-based headers and passes a cookie jar to yt-dlp. A setup-flow change alone will not enable playback.
- Google YouTube Data API authorization is not an entitlement to obtain audio streams. Do not implement cookie extraction, access-control circumvention or undocumented token exchanges.
- Google external OAuth apps in Testing generally receive refresh tokens that expire after seven days for YouTube scopes.

## YTO-01: isolated metadata capability probe

In a dedicated virtual environment, install ytmusicapi==1.12.3. Run python probe.py interactively on a trusted machine. Use your own Google Cloud project with YouTube Data API v3 enabled and OAuth client type TVs and Limited Input devices. Complete consent on Google's original page. Never paste secrets into chat or commit them. No token is written by the probe; it reports metadata capability status only, and does not attempt audio playback.

Offline tests: python -m unittest discover -s music_assistant_alexa_patched/oauth_poc -v

## Integration gates

1. Confirm real-account OAuth metadata authorization with a controlled test account and verify renewal/revocation.
2. Specify a supported audio playback interface. If unavailable, keep OAuth metadata-only and do not advertise the provider as a playable replacement.
3. Only after a viable playback interface is established: add native setup-flow selection (cookie legacy vs OAuth), secure storage, explicit consent and reauth, an OAuth client adapter for library helpers, and tests for expired/revoked tokens. Keep legacy behavior unchanged.
4. Integration tests: search, library, token renewal, playback, queue operations, Alexa commands, restart, disconnect, multiple instances. No production deployment until gates pass.

References:
- https://ytmusicapi.readthedocs.io/en/1.12.3/setup/oauth.html
- https://developers.google.com/identity/protocols/oauth2/limited-input-device
- https://developers.google.com/identity/protocols/oauth2
- https://github.com/music-assistant/server/blob/2.10.15/music_assistant/providers/ytmusic/setup_flow.py
- https://github.com/orgs/music-assistant/discussions/4252
- https://github.com/orgs/music-assistant/discussions/5737
