# Security hardening candidate — not approved for deployment

Base: e9048aa8b24cd72533a610c5a3bbd3454a7f088d. Version 0.0.45-beta.

This candidate removes simulator bypass, requires the configured ASK skill ID and SDK verification, requires API credentials, checks actual Supervisor ingress peer, limits public traffic, and authorizes stream routes using scoped HMAC capabilities. The stream secret is generated locally and transferred over the authenticated HA registration API. No new firewall rules are required.

Before installing or enabling Nabu Casa: run python -m unittest discover -s tests -v, compile Python and check shell scripts, build the add-on, test real Alexa signature rejection and acceptance, test direct LAN auth and HA ingress, confirm registration and audio streaming on 2.10.15, confirm AppArmor and dependency versions, confirm clean rollback and removal of public routes on disable. The add-on still requires write access to Home Assistant configuration and a Supervisor token; this remains a trust boundary. Expiring URLs are bearer capabilities; protect logs and backups. No live security tests have been completed. Do not merge or deploy before validation.

## 0.0.46-beta

Local browser validation uncovered Host-derived status API requests. Use fixed loopback endpoints for all four checks and disallow HTTP redirects; this avoids sending Basic Auth credentials to an external hostname. Runtime validation pending. Keep Nabu Casa disabled until completed.

## 0.0.47-beta

Restrict setup authorization link to ASK output with the HTTPS Login with Amazon authorization endpoint. Do not automatically open links. Regression test added; runtime validation pending.

## 0.0.48-beta

Forward and require Signature-256 rather than the obsolete Signature header in the HA bridge, matching ASK SDK SHA-256 verification. No signature bypass. HA integration version 1.1.1; Core restart required after app copies updated files. Added regression test; real-device verification pending.

## 0.0.49-beta

Allow the registered Music Assistant 2.10.15 single-item audio route `/single/` in both signers, preserving exact-path/query HMAC and expiry checks. Confirmed route in upstream streams/controller.py and live hr4 playback logs. Regression test added; runtime validation pending.

## 0.0.50-beta

German and English static help and exception responses avoid embedding the entire stream metadata dictionary in SSML. Missing-stream response is localized. Removed selected URL-bearing logs in launch and shared-store read path. Retains 0.0.49 stream authorization changes. Regression tests added; simulator/device validation and full log audit pending.

## 0.0.51-beta

Normalize Music Assistant FLAC audio paths to MP3 before signing. Keep signed stream URLs immutable in the metadata reader. Live authenticated API read confirmed a signed `.flac` path was subsequently requested as `.mp3`, causing HTTP 403. Added regression test with percent-encoded Unicode path and signature tampering. No change to Home Assistant custom integration 1.1.2. Deployment and end-to-end testing pending.

## 0.0.52-beta

Allow signed Universal Group streams at `/ugp/ugp_<id>.mp3` and `.flac`, restricted to exact group path and signed query. Confirmed dynamic route and query behavior in Music Assistant 2.10.15 universal_group/player.py. Live group playback failed on unsigned `/ugp/` route. Integration 1.1.3 requires reload or HA restart after update. Regression test added; runtime test pending. Spotify source-stream concurrency errors are separate and not fixed by this change.

## 0.0.53-beta

Use the Core 2026.12 Supervisor passthrough client accessor (lazy singleton) instead of relying on the client having already been created in hass.data; retain legacy fallback for older Core. Add safe discovery warnings without stream URLs or credentials. Observed HTTP 503 after Core restart; the exact response body could not be retrieved via available tools. Hypothesis requires runtime verification. HMAC policy unchanged. Integration 1.1.4 requires Core restart. Regression test added, not executed.

## 0.0.54-beta candidate

See PLAYBACK-STABILITY.md for scope and remaining test gates. HMAC and Amazon request verification unchanged. Not production approved.
