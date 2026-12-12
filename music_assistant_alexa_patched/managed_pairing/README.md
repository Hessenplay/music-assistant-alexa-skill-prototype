# Managed Music Authentication – scoped device pairing POC

Target: patched MA 2.10.15-p2. A transport-independent pairing core, not exposed by the production server or installed in its Dockerfile.

The native MA auth/token/create API grants the target user's permissions and cannot restrict a token to the proposed YTM-only status operation. Do not issue an administrator token to the managed app. Use a distinct opaque capability, which the generic MA API never accepts.

Prototype:
- Device creates a pending request and receives a high-entropy private device secret and separate human approval code.
- Administrator explicitly approves the human code inside a trusted MA context.
- Device polls with its private proof. Pending requests expire after five minutes. Approved requests may be redeemed only once.
- Result grants only ytmusic.status.read for 24 hours. Store only digests in server memory. Revocation is immediate. The result exposes aggregate provider availability, not credentials, names, configuration or playback claims.
- Bounded state and rate limits. Restart invalidates all pending requests and grants. Durable grants are not implemented yet.

Next integration gates:
1. MA adapter with native authenticated admin approval and revocation. The administrator parameter of the core must come from actual MA auth context, never a request field. Approval UI must clearly identify requested scope; do not make silent grants.
2. Dedicated HTTPS-only transport with no secret logging, no generic API token acceptance, no credentials in URL, per-client/global rate limiting and response cache prevention. MA's generic JSON-RPC endpoint logs redacted arguments at verbose level and needs a separate review before use for device proofs.
3. Secure durable hashed grant storage and expiry; client stores only its explicitly issued scoped capability. Explicit disconnect/revoke workflow.
4. App pairing UI and integration tests using synthetic accounts first. Only then real-instance test.
5. The pairing grants access to MA status only. Google/YouTube authorization is independent and still requires the provider's supported login mechanism. No interception, extraction or forwarding of Google session data.

Offline tests: python -m unittest discover -s music_assistant_alexa_patched/managed_pairing -v

Reference: https://github.com/music-assistant/server/blob/2.10.15/music_assistant/controllers/webserver/auth.py


## Durable grants and transport adapter

GrantStore uses a private directory (0700), SQLite file (0600), SHA-256 digests, a bounded grant count and wall-clock expiry. Previously issued grants survive restart until expiry or revocation; pending requests never survive restart. The 24-hour lifetime is intentionally a pilot default, not indefinite authorization.

PairingHTTP is an experimental aiohttp adapter for direct HTTPS only. It rejects query strings, foreign browser origins, oversized requests and extra body fields. It does not trust forwarded TLS headers. Administrative approval and revocation depend on an injected trusted administrator-authentication callback. Synthetic tests exercise the callback; binding to the actual Music Assistant authentication context and an approval UI remains required. Do not register these routes on the live server until that binding and reverse-proxy behavior are reviewed. Its dedicated scoped capability is not accepted by the generic MA API. No Google account credentials are handled.

The adapter requires a thread-safe redacted provider snapshot callback. Native MA integration must capture the snapshot on the server event loop, not traverse mutable provider state from a worker thread. Direct TLS is required for this prototype; HA ingress termination is not yet supported. Tests are synthetic, not a live-system authorization or playback test.


## Native MA binding

`ma_binding.make_routes(controller)` binds the adapter to MA's existing `get_authenticated_user` and requires an administrator over direct TLS for approval/revocation. Forwarded HA ingress identities are not accepted by this pilot. Provider snapshots are captured on the MA event loop, with only aggregate availability crossing into the worker. The grant store uses MA's private storage directory. `apply_binding.py` validates the exact official 2.10.15 controller Git blob before registering routes, and compiles the patched source. Route registration is disabled by default unless MA_MANAGED_PAIRING_ENABLED=1.

CI exercises the binding with mocked MA authentication, non-admin denial, rejection of ingress identities and event-loop access to provider state. A source-patch check validates the actual upstream controller. This is not yet a full-image integration test. The patch is not included in the live image build and no live endpoint has been enabled.

Remaining: real HTTPS integration, authenticated approval UI, client pairing, disconnect/revocation, and a production authorization lifetime policy. Direct TLS is a deliberate current limitation. No Google session material or general MA administrator token is transferred to the manager. Google authorization remains a separate unresolved requirement.

## Administrative approval page (alpha.5)

When the opt-in binding is installed, open the known direct HTTPS MA origin at `/managed-music/v1/admin`. The page uses native MA built-in sign-in, requires explicit confirmation, supports code approval and grant-ID revocation, and clears the password from the form immediately. The temporary native session is held only in browser memory and revoked after each operation (a failure is surfaced to the administrator). No existing browser token is read, and no administrator token or password is sent to the Auth Manager. The server independently checks the native administrator role. No Google credentials are requested or accepted. Static content is HTTPS-only, non-cacheable and protected by a restrictive CSP. HA ingress and reverse-proxy TLS termination remain unsupported. This is a standalone MA-hosted pilot page, not yet integrated into the Vue navigation. A real direct TLS integration test is still required.

## HA Ingress approval pilot

Enable both `MA_MANAGED_PAIRING_ENABLED=1` and `MA_MANAGED_PAIRING_INGRESS_ENABLED=1` in an isolated test instance. The relative ingress route `managed-music/v1/ingress/admin` uses the existing HA session and native MA ingress peer/listener verification. It requires enabled MA admin and current HA admin status; requests fail closed if HA role resolution fails. Browser writes require matching HTTPS Origin, same-origin fetch metadata and an explicit custom header. No credentials are passed to the manager. Direct device start/poll/status still require verified TLS; this change does not implement the separate device transport. Native Supervisor proxy Host preservation and actual HA identity resolution still need live validation. No production deployment until those gates pass.
