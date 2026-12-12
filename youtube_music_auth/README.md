# YouTube Music Auth Manager – pilot 0.3.0-alpha.1

This app is an optional browser container, independent of the Alexa skill and Music Assistant server. It is not a custom cookie collector. It uses an isolated Firefox session and a local setup dashboard. Browser extensions are not a required dependency.

## Status

Pilot only. Do not install on a production system until the image build, protected ingress, profile persistence, extension review and Music Assistant compatibility checks pass. No automatic extension installation or credential handling code is included.

## Setup after approval

1. Configure a unique browser access password of at least 16 characters under the app options, either directly in the masked password field or using the Home Assistant secret reference `!secret ytmusic_browser_password`. Use the protected HA HTTPS UI only.
2. Start the app and open its admin-only ingress panel. The separate browser login username is `ytmusic`. The app publishes no host ports, and native VNC access is disabled.
3. Sign into the genuine YouTube Music website yourself, completing Google MFA if required. A dedicated Premium family account is preferable. Do not enable Firefox Sync or save your Google password.
4. Check the discovered Music Assistant and PO Token Generator health on the local setup page.
5. Use the official Music Assistant provider setup over your trusted HTTPS access. The current provider requires its own authorization input; no automatic Google session transfer is available through the supported setup flow.
6. Verify playback from the YouTube Music provider. The existing PO Token Generator is independent of this app.

The upstream extension advertises at-most-hourly updates, avoidance of updates during YouTube playback and retry after authentication failure. These claims require pilot validation. The app preserves its browser profile in /data/profile. Google can still revoke sessions and require manual reauthentication.

## Native HA secret handling

Home Assistant Supervisor resolves secret references before writing `/data/options.json`. The entrypoint validates the resolved password before starting the browser and passes it only into the local process environment, not into the image or Docker configuration. The app does not mount or read Home Assistant's global secrets file. The browser profile remains private runtime state, not a YAML secret. Home Assistant's secrets.yaml is not an encrypted vault. The app requests backup exclusion for the profile and options file; this does not exclude Supervisor metadata or HA configuration backups. Validate backup contents with synthetic data before production use and protect backups with encryption. After restore, plan for a fresh sign-in.

## Security / release gates

- Validate that ingress is admin-only and protected by HTTPS; the browser backend listens on loopback only (5801), and the dedicated ingress reverse proxy on 5800 accepts only the Supervisor IP 172.30.32.2. Separate browser web authentication remains enabled as defense in depth. Never publish port 5800, enable native VNC or make the browser available to unauthenticated users.
- Verify that missing/short/unresolved browser passwords prevent startup, and direct internal unauthenticated requests cannot access the GUI or WebSocket.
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

## CI runtime isolation

A synthetic-account-free container smoke test exercises the Supervisor-only proxy, rejects an unauthorized peer, checks closed external GUI/VNC ports and checks persistent profile state after container replacement. CI uses an isolated internal network. This does not substitute for testing actual HA ingress routing, access-control or backup contents.

## Remaining work

YTA-01: MA 2.10.15 setup contract verified; direct authorization not supported. Extension removed from required dependencies.
YTA-02: build and ingress/profile smoke tests.
YTA-03: authorized connection and automatic refresh pilot.
YTA-04: reauthentication notifications and disconnect workflow.
YTA-05: security and playback regression tests.

## 0.1.3

Fix nginx startup under the unprivileged service account by using writable runtime log paths; keep the ingress ACL and loopback backend unchanged.

## 0.1.4

Rewrite upstream root-relative webauth redirects to the trusted Home Assistant ingress prefix and scope browser-auth cookies to that app path. Require Home Assistant 2026.12.0 for trusted X-Forwarded-Prefix handling. Runtime CI checks both modern and legacy prefix headers. No changes to the authentication requirement or Supervisor-only ACL.

## 0.2.0-alpha.1 — integrated setup

The dedicated browser opens a local, read-only setup screen with automatic Music Assistant discovery. Only fixed standard service origins are probed via unauthenticated GET /info. No credentials, account/session data, provider configuration or server identifiers are returned. The HTTP setup service listens on loopback only; the existing authenticated Ingress and browser profile are unchanged. Firefox policies disable browser account sync, password saving and telemetry. This is a partial alpha, not yet seamless provider provisioning or automatic session renewal. The signed third-party extension was identified on Mozilla but its package could not be downloaded for review. Do not silently deploy it into an already authenticated browser. No extension is bundled in this alpha. Do not use any unofficial credential capture code.

## 0.2.0-alpha.2 — no mandatory extension

The exact upstream Music Assistant 2.10.15 setup flow requires username, cookie (SECURE_STRING), and po_token_server_url. Its supported setup flow has no OAuth or browser-session handoff. The provider tests PO availability with GET /ping; the local setup screen now checks the installed HA PO app at its fixed service address using the same read-only endpoint. This is a deployment-specific default, not universal discovery. No cookie interception or extraction is implemented. Full automatic authorization remains blocked on a supported authorization mechanism; do not claim unattended reauthentication.

Source: https://github.com/music-assistant/server/blob/2.10.15/music_assistant/providers/ytmusic/setup_flow.py


## 0.3.0-alpha.1 — managed service

Architecture: preserve the isolated browser and existing ingress, with a separate loopback-only health service. Background monitoring runs every 60 seconds and publishes a redacted cached snapshot to the local UI. Network discovery and PO health are unauthenticated. The optional MA adapter reads only the existing `providers` API (requires the PROVIDERS_READ permission). Configure the intended HTTPS origin and a Music Assistant API token in the protected HA options, not a Google token. Do not send a token to any automatically discovered address; no HTTP fallback, certificate bypass, redirect or environment proxy is allowed. The token is optional; the default deployment performs only unauthenticated health checks.

State model: starting, MA unreachable, PO unreachable, MA authorization/configuration required, provider setup required, loaded, degraded, unknown or check failed. A loaded provider does not prove a valid Google session or successful playback. No provider write or automatic retry/reload, no browser profile inspection and no credential interception. No new published ports. Browser profile remains at its existing path.

### Next gates

- Validate API permission and status semantics against actual MA instance.
- Verify supported provider setup/reauthorization mechanism; no automatic Google session handoff is available yet.
- Implement notifications and explicit user-authorized recovery once the provider health contract is validated.
- Only consider a provider patch when necessary; keep the existing Alexa patch untouched.
- Verify live browser access, restart and playback independently before enabling watchdog or auto-start.

The alpha is not the final seamless login solution. Existing Google login does not itself authorize Music Assistant.

## 0.3.0-alpha.2

Adds bounded in-memory status transition history, snapshot isolation, freshness detection and state-specific recovery guidance. The service retries read-only checks each cycle. No automatic provider restart or Google reauthentication. Events are reset on app restart; no sensitive data or authentication material is included.


## 0.3.0-alpha.3 — guided MA connection

Discovery groups aliases using the internal server ID; the ID is never returned to the UI. The UI shows an HTTPS origin advertised by the server, if unambiguous. Advertisements are not proof of identity: the operator must confirm their known origin before opening it. The manager does not automatically connect to this advertised URL or send any token there. If there is no suitable HTTPS origin, use the known Home Assistant entry point.

The MA 2.10.15 native auth/authorization_url command validates return_url against the MA base/external URLs. The loopback setup UI is a separate origin, so the existing OAuth redirect flow does not provide a supported callback for this manager. Guest join codes are not a general service-account authorization flow. Do not bypass these restrictions or extract browser sessions. An upstream-compatible explicit device authorization or service-account pairing feature is a possible future MA patch; it requires scope enforcement, approval, expiry, revocation and tests. The optional existing read-only status-token configuration remains required for authenticated status. This release adds guided navigation, not completed automatic pairing.

Source: https://github.com/music-assistant/server/blob/2.10.15/music_assistant/controllers/webserver/auth.py


## 0.3.0-alpha.4 — device pairing client

The loopback setup UI can explicitly start pairing against an operator-confirmed, trusted HTTPS origin. It displays the human code and polls every five seconds while the page is open. Device proof and the resulting narrow capability remain server-side; only the code, scope, state and non-secret grant ID are displayed. The capability is saved atomically in /data/managed_pairing/grant.json (0600, parent 0700), which is excluded from app backups by configuration (actual backup content still requires validation). Pending requests remain in memory. The existing health manager uses the scoped status endpoint instead of the broad MA API token when a grant exists; expiry or rejection does not trigger a fallback. Local disconnect deletes the client grant; admin revocation on MA is separate. No changes to the Google browser profile or provider authorization.

This client requires the experimental MA pairing routes on a certificate-validated direct HTTPS origin. The native administrative approval UI, deployed MA image integration, and actual end-to-end TLS test remain outstanding. A stored grant is not proof of connectivity or playback. No deployment until the integration gates pass.
