# Managed Music Pairing alpha.6 – integration candidate

This branch combines the patched MA-side pairing implementation and the auth-manager client by importing only the client application and its documentation/tests onto the MA-side branch. The existing Alexa patch remains unchanged. The separate integration Dockerfile uses the official MA 2.10.15 image plus the opt-in managed-pairing patch only.

Run with `docker build -f integration/Dockerfile.ma-pairing -t ma-pairing:ci .`, `docker build -t ytmusic-auth-pilot:ci youtube_music_auth` and `bash integration/pairing-e2e.sh` (disposable Docker host only). The script creates ephemeral storage, a private internal Docker network and a unique one-day CI certificate authority. Neither real accounts nor live MA/HA instances are used.

Gates: actual MA native setup and login, explicit administrator approval, rejection of unauthorized and wrong-scope requests, TLS verification, status-only grant, persistence across both container restarts, native admin revocation, client health detection and local disconnect. MA runs in safe mode; no actual YouTube provider or playback is validated. The admin page is standalone and the test checks route delivery plus the underlying native API, not browser interaction. HA ingress termination is intentionally still unsupported; no forwarded identity or TLS header is trusted. The existing production image is not changed. Google authorization remains separate.

CI must pass before any real-instance rollout. The test-specific trust root is never included in the production image.

The test network deliberately has no default route to the Internet. The fresh MA test configuration uses native `zeroconf_interfaces: all` so Zeroconf binds explicit container interfaces rather than depending on a default multicast route. No production networking changes or additional container privileges are needed.

CI CA and leaf certificates explicitly include RFC 5280 key usage and identifiers. The shell harness verifies the chain with `openssl verify -x509_strict -purpose sslserver -verify_hostname` before startup; readiness separately checks Docker DNS, TCP, certificate-validating TLS, and the MA HTTP endpoint. No verification flags are relaxed.
