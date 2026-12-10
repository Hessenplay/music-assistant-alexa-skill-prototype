#!/usr/bin/env python3
"""Source-verified automatic lost-flow recovery patch, stable 2.10.15 only."""
import argparse
import difflib
import hashlib
import importlib.metadata
import importlib.util
from pathlib import Path

RELATIVE = Path("music_assistant/controllers/player_queues/controller.py")
BLOB = "d4c4918e6a0a9776fa0aeea06ae9fba7c7a4fd69"
OLD = """            await self.resume(queue_id, fade_in=False)

    def _resolve_default_toggles"""
NEW = """            queue = self._queue_data[queue_id].queue
            player = self.mass.players.get_player(queue_id)
            item = queue.current_item
            if (
                player is not None
                and player.provider.domain == "alexa"
                and queue.flow_mode
                and not queue.ended
                and item is not None
                and item.media_type == MediaType.TRACK
                and self.index_by_id(queue_id, item.queue_item_id) is not None
            ):
                # A wall clock is not an audible-audio checkpoint.
                self.logger.info(
                    "Alexa lost-flow recovery: restart track at 0s (estimated %.2fs)",
                    queue.corrected_elapsed_time,
                )
                await self.play_index(queue_id, item.queue_item_id, 0, False)
                return
            await self.resume(queue_id, fade_in=False)

    def _resolve_default_toggles"""


def render(root):
    path = root / RELATIVE
    raw = path.read_bytes()
    actual = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw, usedforsecurity=False).hexdigest()
    if actual != BLOB:
        raise ValueError("Unsupported or modified upstream queue controller; no files written")
    before = raw.decode("utf-8")
    if before.count(OLD) != 1:
        raise ValueError("Unexpected recovery patch anchor")
    after = before.replace(OLD, NEW, 1)
    compile(after, str(RELATIVE), "exec")
    return before, after


def installed_root():
    if importlib.metadata.version("music-assistant") != "2.10.15":
        raise ValueError("Recovery patch only audited for Music Assistant 2.10.15")
    spec = importlib.util.find_spec("music_assistant")
    if not spec or not spec.origin:
        raise ValueError("Package not found")
    return Path(spec.origin).resolve().parent.parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path)
    parser.add_argument("--diff", action="store_true")
    args = parser.parse_args()
    root = args.source_root or installed_root()
    before, after = render(root)
    if args.diff:
        print("".join(difflib.unified_diff(before.splitlines(keepends=True),
            after.splitlines(keepends=True), fromfile=f"a/{RELATIVE}", tofile=f"b/{RELATIVE}")), end="")
    else:
        (root / RELATIVE).write_text(after, encoding="utf-8")
        print("Applied direct Alexa lost-flow recovery patch")


if __name__ == "__main__":
    main()
