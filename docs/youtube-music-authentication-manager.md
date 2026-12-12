# YouTube Music Authentication Manager

Status: Proposed / implementation backlog
Date: 2026-12-11

## Goal

Provide a user-initiated, browser-based YouTube Music connection workflow for a self-hosted Music Assistant installation. The user opens a protected Home Assistant page, signs into the original Google service, and authorizes the local integration. No manual copying of session data, permanently running desktop PC, or separate Git repository should be necessary.

## Scope and architecture

- Implement as an optional, isolated Home Assistant app within this repository, not in the existing Alexa skill's public HTTP service.
- Prefer integrating existing maintained browser and authentication components over writing a new browser or authentication stack. Review the existing YT Music Cookie for Music Assistant browser extension for compatibility, security, licensing and reuse options.
- Use Home Assistant Ingress for the administrator-only management UI; a dedicated persistent browser profile belongs to the local installation.
- Present the genuine Google sign-in page and allow the account owner to complete MFA or other interactive challenges directly. Never proxy or record passwords, MFA codes or general browser traffic.
- Prefer official authorization mechanisms whenever available. For compatibility with the current Music Assistant provider, evaluate a narrowly scoped, explicitly authorized local session handoff using existing integration functionality. Confirm applicable service terms and the supported Music Assistant API before implementation.
- Keep the existing YT Music PO Token Generator independent; it handles playback tokens, not Google sign-in.
- Keep Alexa, Spotify and other providers unchanged.

## Functional requirements

1. A protected status page with Connect, Reconnect, Disconnect and health status.
2. Connect opens an isolated browser session for the account owner. Display progress without exposing session secrets.
3. Persist only the authorized account's dedicated browser profile across app restarts.
4. Use the supported Music Assistant configuration interface; verify compatibility with the installed version, preserve unrelated provider settings and validate the resulting connection.
5. Check health periodically with bounded backoff. Avoid unnecessary updates, overlapping refreshes and interference with active playback.
6. If Google requires interactive reauthentication, notify the administrator once per incident; do not bypass MFA, CAPTCHA, consent or account-security challenges.
7. Disconnect clears local authorization state and provides instructions for revoking the corresponding Google session.
8. Automatic startup and observable health, with independent deployment and rollback.

## Security and privacy requirements

- Explicit account-owner consent; no collection of credentials from other browsers, devices, accounts or arbitrary websites.
- No TLS interception, traffic capture, credential logging, password storage, or public authentication endpoint.
- No browser profile, authorization data, API secrets, real account identifiers, or sensitive debugging artifacts in Git, CI or exported diagnostics.
- Restrict UI access to authorized HA administrators and internal service communication to the intended Music Assistant instance. Validate destinations and protect state-changing requests against CSRF.
- Treat session material as sensitive credentials. Use least privilege, restricted local storage and redacted logs. Review backup handling and deletion.
- Do not expose browser debugging interfaces or reuse the Alexa skill's internet-facing routes.
- Review upstream extension source and license before adopting it; preserve required notices.

## Work packages

- YTA-01: Verify current Music Assistant provider configuration/API, supported authorization options, existing browser extension and its license; record compatibility findings.
- YTA-02: Evaluate reusable Home Assistant browser/Ingress packaging; define isolated persistent profile and administrator-only access.
- YTA-03: Integrate consent-driven connection and reconnection UI with the supported local Music Assistant authorization workflow.
- YTA-04: Add health checks, bounded retry, notifications, disconnect and redacted diagnostics.
- YTA-05: Add mocked tests, security review, deployment documentation and pilot acceptance test.

## Acceptance criteria

- The account owner connects via Home Assistant using a genuine Google login, without copying credentials manually.
- Connection remains usable across an app restart where the service still recognizes the session.
- A revoked/expired session produces a clear reauthentication-required state rather than endless retries.
- Playback and unrelated Spotify/Alexa settings are unaffected by authorization maintenance.
- No session material appears in repository contents, logs or diagnostic responses.
- Installation, rollback and disconnect are documented and tested.
- No claim of indefinite session validity: Google can revoke sessions or require reauthentication at any time.

## References

- Music Assistant YouTube Music provider: https://www.music-assistant.io/music-providers/youtube-music/
- Existing extension to evaluate: https://addons.mozilla.org/firefox/addon/b246d3f55b284de591d0/
- Existing Home Assistant browser app repository to evaluate: https://github.com/mincka/ha-addons

This is a design/backlog document, not a released or deployed implementation.
