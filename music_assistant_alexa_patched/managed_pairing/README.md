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
