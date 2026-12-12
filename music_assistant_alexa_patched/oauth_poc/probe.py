"""Interactive feasibility probe; not installed in the production image.

Use a Google Cloud OAuth client you own (TVs and Limited Input devices).
Only metadata operations; no cookie access, audio extraction or token output.
"""
from getpass import getpass
import json
import logging


def probe(ytm):
    """Report only capability status, not personal library or authentication data."""
    result = {}
    for name, operation in (
        ("library_playlists", lambda: ytm.get_library_playlists(limit=1)),
        ("library_tracks", lambda: ytm.get_library_songs(limit=1)),
        ("search", lambda: ytm.search("music", filter="songs", limit=1)),
    ):
        try:
            operation()
            result[name] = "ok"
        except Exception:
            # API errors can include private request information. Do not print them.
            result[name] = "failed"
    result["audio_playback"] = "not_tested"
    return result


def main():
    from ytmusicapi import OAuthCredentials, YTMusic, setup_oauth

    # Prevent verbose HTTP logs; secrets are never passed as CLI arguments.
    logging.disable(logging.CRITICAL)
    client_id = input("Google OAuth client ID: ").strip()
    client_secret = getpass("Google OAuth client secret: ")
    if not client_id or not client_secret:
        print("Client credentials required.")
        return 2
    try:
        # Consent occurs on Google's site; no password is requested by this app.
        token = setup_oauth(client_id, client_secret, filepath=None, open_browser=False)
        ytm = YTMusic(auth=token.as_dict(), oauth_credentials=OAuthCredentials(client_id, client_secret))
        print(json.dumps(probe(ytm), indent=2))
    except (Exception, KeyboardInterrupt):
        print("OAuth probe did not complete. No credentials were printed or saved by the probe.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
