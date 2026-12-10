# 0.0.55-beta blocks 02/03 — Physical identity and active groups

- Map each Echo to its own MA Alexa player, not a static universal group. MA 2.10.15 server's _get_player_with_redirect and get_active_queue already resolve the current group at command time. The existing next/pause/stop/play commands use physical IDs and server redirection; previous/start-over resolve the live queue explicitly.
- Existing UGP mappings are retained on disk but no longer used for physical playback or commands. Re-pair those Echos explicitly. No guessed group member migration.
- Unpaired skill launches now announce a short-lived six-digit code, bound to the verified request device. Enter it in authenticated devices UI and select the exact physical player from MA's Alexa catalog. Mapping is atomic and one-to-one. Codes expire, are single-use, bounded and never included in URL paths. Simultaneous pairings remain separate. Existing mappings to physical IDs continue unchanged.
- Unpaired request scope cannot fall back to another room's stream. Legacy diagnostic store selection remains unchanged, not used to select streams for an unpaired request.
- This is assisted one-time pairing, not fully automatic discovery. Alexa gives an opaque ID and an unqualified launch cannot reliably establish MA device identity. A future target-bound launch ticket (provider/model changes) can automate this after review.
- Real Echo pairing, MA catalog compatibility, concurrent playback, group pause/resume fan-out and source timing are not yet validated. No production deploy. 
