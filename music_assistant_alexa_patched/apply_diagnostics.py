#!/usr/bin/env python3
"""Source-verified flow diagnostics; no playback policy changes."""
import argparse
import difflib
import hashlib
from pathlib import Path
from apply_recovery import installed_root

RELATIVE = Path("music_assistant/controllers/streams/audio.py")
BLOB = "a7b5e96f60cd9559613433a883435a4bd83c6395"


def replace_once(source, before, after):
    if source.count(before) != 1:
        raise ValueError("Unexpected diagnostic patch anchor")
    return source.replace(before, after, 1)


def render(root):
    raw = (root / RELATIVE).read_bytes()
    if hashlib.sha1(f"blob {len(raw)}\0".encode() + raw, usedforsecurity=False).hexdigest() != BLOB:
        raise ValueError("Unsupported or modified upstream audio source; no files written")
    before = raw.decode("utf-8")
    after = replace_once(before,
        "                item_stream = await incoming_prefetcher.take(queue_track, int(raw_seek_position))",
        """                diagnostic_start = asyncio.get_event_loop().time()
                item_stream = await incoming_prefetcher.take(queue_track, int(raw_seek_position))""")
    after = replace_once(after,
        """                            source_buffer = queue_track.streamdetails.buffer
                            # inform the queue""",
        """                            source_buffer = queue_track.streamdetails.buffer
                            self.logger.info(
                                "Flow audio ready: queue=%s item=%s seek=%.3fs wait=%.3fs",
                                queue.queue_id, queue_track.queue_item_id,
                                raw_seek_position, asyncio.get_event_loop().time() - diagnostic_start,
                            )
                            # inform the queue""")
    after = replace_once(after,
        """                    # the audio sent so far will still play out; keep the play log entry""",
        """                    self.logger.warning(
                        "Flow source interrupted: queue=%s item=%s seek=%.3fs pcm=%.3fs",
                        queue.queue_id, queue_track.queue_item_id,
                        raw_seek_position, bytes_written / pcm_sample_size,
                    )
                    # the audio sent so far will still play out; keep the play log entry""")
    after = replace_once(after,
        """                    play_log_entry.seconds_streamed = 0
                    if last_fadeout_part:""",
        """                    play_log_entry.seconds_streamed = 0
                    self.logger.warning(
                        "Flow source empty: queue=%s item=%s seek=%.3fs wait=%.3fs",
                        queue.queue_id, queue_track.queue_item_id,
                        raw_seek_position, asyncio.get_event_loop().time() - diagnostic_start,
                    )
                    if last_fadeout_part:""")
    compile(after, str(RELATIVE), "exec")
    return before, after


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


if __name__ == "__main__":
    main()
