#!/usr/bin/env python3
"""Minimal, source-verified Alexa command override for Music Assistant.

Build against a clean official image. No runtime injection, Docker socket,
network credentials, or modifications to the separately installed official app.
"""
from __future__ import annotations

import argparse
import ast
import difflib
import hashlib
import importlib.metadata
import importlib.util
import json
from pathlib import Path

STABLE = "2.10.15"
DEV = "8455dcfab6db84884e166e53e58c515a58667eed"
PROFILES = {
    STABLE: ("57f007fe9ae4eb314c39a5587420e71469907cfc",
             "c406d48651ddaa0280b5aa554ab08da9f654af35"),
    DEV: ("e71590a1e9aedb1fa4147fd0c65a31a9f3ee5635",
          "dbd46ebba01187c7f4402b89dd9bb5fccb13a62a"),
}
RELATIVE = Path("music_assistant/providers/alexa")
KEY = "alexa_play_command"


def git_blob_id(data: bytes) -> str:
    """Compare the exact source bytes to the audited upstream Git blob."""
    return hashlib.sha1(f"blob {len(data)}\0".encode() + data, usedforsecurity=False).hexdigest()


def replace_once(source: str, old: str, new: str) -> str:
    if source.count(old) != 1:
        raise ValueError(f"Expected exactly one patch anchor: {old[:80]!r}")
    return source.replace(old, new, 1)


def patch_python(source: str) -> str:
    source = replace_once(
        source,
        'CONF_ALEXA_LANGUAGE = "alexa_language"\n',
        'CONF_ALEXA_LANGUAGE = "alexa_language"\n'
        'CONF_ALEXA_PLAY_COMMAND = "alexa_play_command"\n',
    )
    source = replace_once(
        source,
        "SUPPORTED_FEATURES: set[ProviderFeature]",
        '''def _resolve_play_command(locale: object, custom_command: object) -> str:
    """Return an explicit command or preserve the existing localized default."""
    if isinstance(custom_command, str) and custom_command.strip():
        return custom_command.strip()
    return ALEXA_LANGUAGE_COMMANDS.get(
        f"play_audio_{locale or 'default'}", ALEXA_LANGUAGE_COMMANDS["play_audio_default"]
    )


SUPPORTED_FEATURES: set[ProviderFeature]''',
    )
    start = source.index("        alexa_locale = self.provider.config.get_value(CONF_ALEXA_LANGUAGE)\n")
    end = source.index('        await self.api.run_custom(ALEXA_LANGUAGE_COMMANDS[ask_command_key])', start)
    # The dev provider conditionally dispatches the command after trying its
    # screen-specific path. Retain the condition and all playback state logic.
    if source[end - 4:end] == "    ":
        # index() matches the last eight spaces of a twelve-space indentation.
        # Recover the exact line start before replacing the decision block.
        end = source.rfind("\n", start, end) + 1
    else:
        end = source.rfind("\n", start, end) + 1
    prior = source[start:end]
    if "ask_command_key" not in prior or "ALEXA_LANGUAGE_COMMANDS" not in prior:
        raise ValueError("Unexpected upstream playback dispatch")
    conditional = "        if not screen_handled:\n"
    if prior.endswith(conditional):
        conditional_to_keep = conditional
    else:
        conditional_to_keep = ""
    source = source[:start] + (
        "        command = _resolve_play_command(\n"
        "            self.provider.config.get_value(CONF_ALEXA_LANGUAGE),\n"
        '            self.provider.config.get_value(CONF_ALEXA_PLAY_COMMAND, ""),\n'
        "        )\n"
        + conditional_to_keep
    ) + source[end:]
    source = replace_once(
        source,
        "await self.api.run_custom(ALEXA_LANGUAGE_COMMANDS[ask_command_key])",
        "await self.api.run_custom(command)",
    )
    source = replace_once(
        source,
        '                default_value="en-US",  # choose a sensible default\n'
        "            ),\n"
        "        )",
        '                default_value="en-US",  # choose a sensible default\n'
        "            ),\n"
        "            ConfigEntry(\n"
        "                key=CONF_ALEXA_PLAY_COMMAND,\n"
        "                type=ConfigEntryType.STRING,\n"
        "                required=False,\n"
        '                default_value="",\n'
        "            ),\n"
        "        )",
    )
    source = replace_once(
        source,
        'interactive setup flow (see \x60\x60setup_flow.py\x60\x60); only the language option is\n'
        "        configurable here.",
        'interactive setup flow (see \x60\x60setup_flow.py\x60\x60); language and the optional\n'
        "        playback command are configurable here.",
    )
    compile(source, "__init__.py", "exec")
    ast.parse(source)
    return source


def patch_strings(source: str) -> str:
    data = json.loads(source)
    entries = data["config_entries"]
    if KEY in entries:
        raise ValueError("Playback command already defined")
    entries[KEY] = {
        "label": "Custom playback command",
        "description": (
            "Optional Alexa command without the wake word. "
            "For example: 'open music assistant' or 'öffne music assistant'. "
            "Leave empty to use the standard command for the configured Alexa language."
        ),
    }
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def render(root: Path, profile: str = STABLE) -> dict[Path, tuple[str, str]]:
    expected = PROFILES[profile]
    paths = [root / RELATIVE / "__init__.py", root / RELATIVE / "strings.json"]
    original = [path.read_bytes() for path in paths]
    actual = tuple(git_blob_id(content) for content in original)
    if actual != expected:
        raise ValueError(
            f"Unsupported or already modified upstream source for {profile}; "
            f"expected Git blobs {expected}, found {actual}. No files written."
        )
    before = [content.decode("utf-8") for content in original]
    after = [patch_python(before[0]), patch_strings(before[1])]
    return dict(zip(paths, zip(before, after, strict=True), strict=True))


def installed_root() -> Path:
    version = importlib.metadata.version("music-assistant")
    if version != STABLE:
        raise ValueError(f"Expected Music Assistant {STABLE}, found {version}")
    spec = importlib.util.find_spec("music_assistant")
    if not spec or not spec.origin:
        raise ValueError("Installed Music Assistant package not found")
    return Path(spec.origin).resolve().parent.parent


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path)
    parser.add_argument("--profile", choices=PROFILES, default=STABLE)
    parser.add_argument("--diff", action="store_true", help="Print unified upstream patch; do not write")
    args = parser.parse_args()
    if args.source_root is None and args.profile != STABLE:
        parser.error("The development profile is for source testing only")
    root = args.source_root if args.source_root is not None else installed_root()
    changes = render(root, args.profile)
    if args.diff:
        for path, (old, new) in changes.items():
            rel = path.relative_to(root).as_posix()
            print("".join(difflib.unified_diff(
                old.splitlines(keepends=True), new.splitlines(keepends=True),
                fromfile=f"a/{rel}", tofile=f"b/{rel}"
            )), end="")
        return
    for path, (_, new) in changes.items():
        path.write_text(new, encoding="utf-8")
    print(f"Alexa custom playback command patch applied to {args.profile}")


if __name__ == "__main__":
    main()
