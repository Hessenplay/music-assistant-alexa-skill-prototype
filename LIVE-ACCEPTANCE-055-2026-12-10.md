# 0.0.55-beta / MA 2.10.15-p2 — live installation and initial acceptance

Date: 2026-12-10, Europe/Berlin. User authorized the controlled installation and tests.
Reviewed commit: 036840a5bf025e8e93f15bef81550441636d0eda. Both candidate container builds succeeded (48607684850). Existing registered HA repositories ha-staging and feature/ma-play-command-patch were fast-forwarded without force to this exact commit; no 0.0.56 or strict-provider experiment included. This makes the other app also visible in the bridge repository; no duplicate app installed.

## Deployment evidence
- Combined encrypted backup f8c8f441 (18:40, 1.19 GB), two app slugs, no failed components. Additional Supervisor pre-update app backups: MA 29a440d5, bridge 9c47d2dd. No restore performed; backup decryption/recovery still not rehearsed.
- MA patch 2.10.15-p2 installed and started around 19:33; registered Alexa players, UGP, ARD Sounds, Spotify, other existing providers. GET /info returned running, upstream server version 2.10.15, API schema 65. Spotify startup rate limit recovered enough to register provider at 19:34:26, actual streaming not proven.
- Bridge 0.0.55-beta installed and started at 19:40; both update entities off. Local authenticated status endpoints HTTP 200, ASK endpoint matches, development testing enabled, Nabu Casa relay connected. Existing three mappings retained: Max's Alexa, Max Bad, Küche. Live MA catalog unavailable.
- Controlled Alexa launches via existing HA Alexa Media Player on Max Bad (19:41:33) and Max Schlafzimmer (19:42:01) reached the new bridge as actual LaunchRequest. Neither had a newly pushed stream; bridge returned missing-stream behavior, no audio directive. This verifies request routing, not playback or timing.
- MA_API_URL and MA_API_TOKEN empty before and after the update. Direct MA players/all HTTP API requires authentication (401). Existing logs before update show MA_API_URL not set on pause. User must create a suitable MA token and configure the bridge; do not expose credentials in GitHub or disable authentication. No pairing change, HA integration change, Alexa Media Player configuration change, or alarm change made.
- Supervisor storage warning during update: 0.4 GB free when repository reload blocked; HA repairs reported 0.8 GB, system health 28.7/30.8 GB used. No additional builds, fault injection, restart cycles or restore attempts on live installation until space is expanded. No backups deleted.

## Acceptance matrix
| ID | Outcome |
|---|---|
| P01 | Pending controlled audible local audio starts |
| P02 | Pending actual Spotify transitions |
| P03 | Blocked: MA API connection/token absent, audible evidence pending |
| P04 | Blocked: authenticated MA API and audible evidence needed |
| P05 | Pending radio/Spotify on independent rooms |
| P06 | Blocked: live catalog and MA control not authenticated |
| P07 | Pending real transport/echo tests; MA API config missing |
| P08 | Pending controlled failure fixtures; disk warning prevents live fault injection |
| P09 | Partial: mappings retained, catalog unavailable; intentional restart test deferred |
| P10 | Pre-update backup verified present, restore not exercised |

## Next gates
Expand HA VM virtual disk (recommend 64–100 GB), confirm free space, create MA API token locally and set MA_API_URL and MA_API_TOKEN in the existing bridge app. Restart only bridge after configuration and verify live catalog. Start actual MA stream on Max Bad / Max Schlafzimmer; capture first audible audio with user/observer, log source-ready and Alexa callbacks; complete P01–P10, no automatic promotion of 0.0.56. Do not delete original app or backups without separate approval. No stable release declaration.
