# YouTube Music Auth Manager – pilot 0.1.0

This app is an optional browser container, independent of the Alexa skill and Music Assistant server. It is not a custom cookie collector. It reuses Firefox and the existing signed YT Music Cookie for Music Assistant extension after administrator review and consent.

## Status

Pilot only. Do not install on a production system until the image build, protected ingress, profile persistence, extension review and Music Assistant compatibility checks pass. No automatic extension installation or credential handling code is included.

## Setup after approval

1. Configure a unique browser access password of at least 16 characters under the app options. Use the protected HA HTTPS UI only.
2. Start the app and open its admin-only ingress panel. The separate browser login username is `ytmusic`. The app publishes no host ports, and native VNC access is disabled.
3. Sign into the genuine YouTube Music website yourself, completing Google MFA if required. A dedicated Premium family account is preferable. Do not enable Firefox Sync or save your Google password.
4. After the extension has been reviewed, install its signed release from Mozilla: https://addons.mozilla.org/firefox/addon/b246d3f55b284de591d0/
5. Configure the extension to connect only to your Music Assistant instance, using its own documented login. Disable extension setting synchronization. Enable automatic updates explicitly after checking the destination.
6. Verify playback from the YouTube Music provider. The existing PO Token Generator is independent of this app.

The upstream extension advertises at-most-hourly updates, avoidance of updates during YouTube playback and retry after authentication failure. These claims require pilot validation. The app preserves its browser profile in /data/profile. Google can still revoke sessions and require manual reauthentication.

## Security / release gates

- Validate that ingress is admin-only and protected by HTTPS; the browser backend is HTTP inside the HA network and has separate web authentication. Never publish port 5800, enable native VNC or make the browser available to unauthenticated users.
- Verify that missing/short browser passwords prevent startup, and direct internal unauthenticated requests cannot access the GUI or WebSocket.
- Review upstream extension source and the actual signed package before installation. It has access to sensitive account session information; do not install merely on the basis of its description.
- Verify the official Music Assistant provider connection and actual supported API in the installed server version.
- Treat the whole browser profile as secret. Do not include it in Git, diagnostics, support bundles or unencrypted backups; review HA backup exclusions before use.
- Verify disconnect/revocation, profile persistence, no interruption during active playback, and behavior after a reboot.
- After pilot success, enable automatic startup and watchdog in the HA UI. They are intentionally not enabled by this draft.

## Dependencies

- Firefox container: https://github.com/jlesage/docker-firefox (pinned version v26.11.3; review and update as required).
- HA packaging reference: https://github.com/Mincka/ha-addons (Apache-2.0; this wrapper is an independent minimal configuration).
- Existing Firefox extension: https://github.com/quadcom/ma-ytmusic-cookie (MIT per upstream; not bundled).
- Music Assistant documentation: https://www.music-assistant.io/music-providers/youtube-music/

## Remaining work

YTA-01: extension package/source review and MA API verification.
YTA-02: build and ingress/profile smoke tests.
YTA-03: authorized connection and automatic refresh pilot.
YTA-04: reauthentication notifications and disconnect workflow.
YTA-05: security and playback regression tests.
