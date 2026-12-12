# YTA-01 — upstream extension compatibility review

Status: partial review; local pilot requires administrator action and end-to-end testing.

Reviewed source: https://github.com/quadcom/ma-ytmusic-cookie, manifest version 1.2.1; Mozilla listing https://addons.mozilla.org/firefox/addon/b246d3f55b284de591d0/.

Findings:
- Upstream is a third-party extension, not an official Google or Music Assistant integration. It handles sensitive authentication material.
- Source-level inspection identified Music Assistant destination configuration, local settings, optional Firefox settings sync, optional host permissions, periodic health checks and playback-aware refresh. Do not enable Firefox Sync or extension settings sync on the dedicated browser.
- The extension requires an already configured YouTube Music provider. Initial creation must use Music Assistant's documented provider setup UI. The extension's update path is not a provider creation flow.
- User must explicitly install the signed extension inside the isolated Firefox profile and approve the intended MA origin. Prefer a trusted HTTPS MA endpoint. Do not request global host permissions or paste account credentials into chat or a third-party form.
- Browser profile persistence and ingress are implemented. Automatic update behavior, MA version compatibility, signed package equivalence to reviewed source, provider creation and playback remain unverified. No extension is bundled and no credential-export logic is added to this repository.
- Current Firefox runtime exceeds the upstream extension's minimum Firefox version of 142.

Pilot sequence:
1. Use the already connected isolated browser and the official Music Assistant setup UI.
2. Install only the intended signed Mozilla extension if the administrator accepts the permissions and trust implications. Verify package and destination before granting permissions.
3. Disable settings sync; configure the existing Music Assistant provider according to the official documentation.
4. Verify the connection manually, then opt into the extension's automatic updates. Keep the existing PO Token Generator independent.
5. Check playback, reauthentication, restart and disconnect. Only enable unattended operation after these checks.

References: https://www.music-assistant.io/music-providers/youtube-music/ and the upstream repository README. This is not a complete security audit or production approval.
