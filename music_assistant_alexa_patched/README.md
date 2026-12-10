# Music Assistant — Alexa Command Patch (experimental)

This is a minimal, locally built derivative of the official Music Assistant 2.10.15 image. It is not a full fork, a running-container injector, or a replacement for the existing Alexa Skill Bridge. The original image entrypoint, frontend, provider credentials, dependencies and HA permissions are retained. The patch changes only the Alexa provider's Python code and English provider strings.

## Behaviour

The Alexa provider configuration gains the optional text field **Custom playback command** (`alexa_play_command`). Enter `öffne music assistant` without the wake word. Blank values preserve the existing language-dependent command. The new value applies only to initial playback, after the stream URL has been uploaded successfully. Existing pause, resume, stop, and screen-specific playback behavior are not modified.

The source is checked against the exact upstream Git blobs before any write. The image build also checks the installed Music Assistant version. The build fails instead of applying an unreviewed patch to a newer release. A separate dev source profile can generate a patch for upstream submission; it is not used in the production derivative.

## Safety and migration

**Not yet deployed.** The original app remains installed and unchanged. Supervisor derives the app identity from its repository and slug, so this derivative is a separate app with separate /data storage. It does NOT automatically inherit the original Music Assistant library, configuration, tokens, provider IDs or credentials.

The two apps cannot run together on their default host-network ports. Do not start the candidate until the original has been backed up and stopped, and a tested configuration/data migration and rollback procedure has been agreed. Do not delete the original. Supervisor's app backup/restore is identity-specific; don't assume that restoring a backup to a different slug is supported. Preserve the existing Bridge and Alexa Media Player / alarm automations. Check the bridge's upstream discovery because two Music Assistant apps may be present.

For rollback after a controlled trial: stop the candidate and restart the original, retaining its untouched data. A real Echo test is still necessary; source-level regression tests do not exercise Amazon's service or live audio.

## Development

The workflow checks the exact upstream 2.10.15 and pinned dev sources, tests the fallback and override, executes the extracted stable playback method with mocks, checks the dev screen path, and verifies that the generated unified diffs apply.

The official source tree is not vendored. Reproduce the review with a clean upstream checkout and:

```sh
python apply_patch.py --source-root /path/to/server --diff
```

Generate a development-branch diff using `--profile 8455dcfab6db84884e166e53e58c515a58667eed` with that exact checkout. A permanent upstream fix is preferred so the original official app can be updated normally.

## Local migration procedure (HA OS)

Create a backup containing only the original app `d5369777_music_assistant` at version 2.10.15. Download the decrypted backup using the authenticated Home Assistant backup UI, and copy it to the private local share as `/share/ma-alexa-migration.tar`. Keep that file confidential: it contains the MA configuration and credentials. Do not upload it to GitHub or external services.

Install the candidate without starting it. Set the original app boot mode to manual and stop the original only after the backup is available. Start the candidate once. Its startup wrapper verifies the backup identity, extracts only regular data files into an isolated staging directory, checks the settings and database, and refuses to overwrite an existing data directory. Supervisor options and cache files are excluded. The candidate slug ends in `_music_assistant` to match the existing bridge discovery logic. Its only additional mount is `share:ro`. No privileged Docker API or host file access is used.

After migration, check the candidate server, original provider IDs and HA connection, and choose Custom playback command = `öffne music assistant`. Verify playback and the current alarm setup. If unsuccessful, stop the candidate and restart the original, restoring its previous boot/watchdog settings if changed. Remove the cleartext migration copy from the local share once verified. No changes are made to the original data. The backup must be freshly made just before cutover if library or provider settings change after export.
