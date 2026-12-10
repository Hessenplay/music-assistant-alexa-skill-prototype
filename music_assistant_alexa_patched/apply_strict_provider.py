#!/usr/bin/env python3
"""SP01/SP02/SP04 experimental strict provider patch on the exact MA 2.10.15 source.

This combines the audited p2 patches with an opt-in per-item provider domain.
The capability deliberately advertises experimental/not ready until full
runtime and expansion coverage is proven. Do not deploy from this branch.
"""
import argparse
import difflib
import hashlib
from pathlib import Path
import apply_recovery
import apply_diagnostics

LOADER = Path("music_assistant/controllers/player_queues/queue_loader.py")
LOADER_BLOB = "60060decce6eebaec6f6e1945a77ec24216d6ff9"
KEY = "alexa_required_provider_domain"


def once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"Unexpected strict provider anchor: {old[:100]!r}")
    return source.replace(old, new, 1)


def verified(root, path, blob):
    raw = (root / path).read_bytes()
    if hashlib.sha1(f"blob {len(raw)}\0".encode() + raw, usedforsecurity=False).hexdigest() != blob:
        raise ValueError(f"Unexpected upstream source: {path}")
    return raw.decode("utf-8")


def controller_patch(source):
    # Insert capability before the existing decorated public endpoint, retaining
    # its original authentication decorator and public API for existing clients.
    anchor = '''    @api_command(
        "player_queues/play_media", required_scope=Scope.QUEUES_CONTROL, allow_impersonation=True
    )'''
    source = once(source, anchor, '''    @api_command("player_queues/strict_provider_capabilities", required_scope=Scope.QUEUES_CONTROL)
    def strict_provider_capabilities(self) -> dict[str, Any]:
        """Experimental contract; bridge must not unlock until ready is true."""
        return {"contract": 1, "ready": False, "mode": "provider_domain",
                "media_types": ["track", "radio", "podcast_episode"]}

''' + anchor)
    source = once(source, '''        shuffle: bool | None = None,
    ) -> None:
        """
        Play media item(s) on the given queue.''', '''        shuffle: bool | None = None,
        required_provider: str | None = None,
    ) -> None:
        """
        Play media item(s) on the given queue.''')
    source = once(source, '''        # A live source is not queue content: it plays on the player while the queue''', '''        if required_provider is not None:
            # Experimental v1: domain, one direct finite item or radio, explicit replace.
            # Do not accept containers/dynamic sources until expansion is audited.
            if (not isinstance(required_provider, str) or not required_provider
                    or len(required_provider) > 80
                    or required_provider != required_provider.strip().lower()
                    or not isinstance(media, str) or option != QueueOption.REPLACE
                    or radio_mode or start_item is not None):
                raise InvalidDataError("Invalid strict provider request")
            media_type, _, _ = await parse_uri(media)
            if media_type not in (MediaType.TRACK, MediaType.RADIO, MediaType.PODCAST_EPISODE):
                raise InvalidDataError("Strict provider container expansion not supported")
            if not any(p.domain == required_provider and p.available
                       for p in self.mass.music.providers):
                raise MediaNotFoundError("Required provider unavailable")
        # A live source is not queue content: it plays on the player while the queue''')
    return once(source, '''            start_from_beginning,
            shuffle,
        )

    @api_command("player_queues/move_item"''', '''            start_from_beginning,
            shuffle,
            required_provider=required_provider,
        )

    @api_command("player_queues/move_item"''')


def loader_patch(source):
    source = once(source, '''        shuffle: bool | None = None,
    ) -> None:
        """Handle play media without acquiring the queue lock."""''', '''        shuffle: bool | None = None,
        required_provider: str | None = None,
    ) -> None:
        """Handle play media without acquiring the queue lock."""''')
    source = once(source, '''        # cancel any pending play_index calls for this queue to prevent conflicts
        self.mass.cancel_timer(f"queue_play_index_{queue_id}")
        self._set_transitioning(queue_id, False)
        if not (queue := self.get(queue_id)):''', '''        # Strict requests validate the full batch before cancelling existing playback.
        if required_provider is None:
            self.mass.cancel_timer(f"queue_play_index_{queue_id}")
            self._set_transitioning(queue_id, False)
        if not (queue := self.get(queue_id)):''')
    source = once(source, '''                    # handle default enqueue option if needed''', '''                    if required_provider is not None and (
                        media_item.media_type not in (MediaType.TRACK, MediaType.RADIO, MediaType.PODCAST_EPISODE)
                        or isinstance(media_item, BrowseFolder) or is_dynamic_source(media_item)
                    ):
                        raise InvalidDataError("Unsupported strict provider media")
                    # handle default enqueue option if needed''')
    source = once(source, '''        # the request resolved in time, so the queue plays for this user from here on''', '''        strict_items = None
        if required_provider is not None:
            if len(media_items) != 1 or source_items and any(is_dynamic_source(x) for x in source_items):
                raise MediaNotFoundError("Strict provider request did not resolve exactly one item")
            strict_items = [build_queue_item(queue_id, cast("PlayableMediaItemType", x))
                            for x in media_items if x and x.available]
            if len(strict_items) != 1 or not any(
                m.available and m.provider_domain == required_provider
                for m in strict_items[0].media_item.provider_mappings
            ):
                raise MediaNotFoundError("Required provider has no available mapping")
            strict_items[0].extra_attributes["alexa_required_provider_domain"] = required_provider
            self.mass.cancel_timer(f"queue_play_index_{queue_id}")
            self._set_transitioning(queue_id, False)
        # the request resolved in time, so the queue plays for this user from here on''')
    source = once(source, '''        queue_items: list[QueueItem] = [
            build_queue_item(queue_id, cast("PlayableMediaItemType", x))
            for x in media_items
            if x and x.available
        ]''', '''        queue_items: list[QueueItem] = strict_items if strict_items is not None else [
            build_queue_item(queue_id, cast("PlayableMediaItemType", x))
            for x in media_items
            if x and x.available
        ]''')
    return source


def audio_patch(source):
    source = once(source, '''        excluded_provider_instances = excluded_provider_instances or set()
        time_start = time.time()''', '''        excluded_provider_instances = excluded_provider_instances or set()
        required_provider = queue_item.extra_attributes.get("alexa_required_provider_domain")
        if required_provider is not None:
            # Resolve actual instance identity, including unavailable instances.
            if queue_item.streamdetails:
                cached_provider = mass.get_provider(queue_item.streamdetails.provider, return_unavailable=True)
                if cached_provider is None or cached_provider.domain != required_provider:
                    raise MediaNotFoundError("Cached stream violates required provider")
        time_start = time.time()''')
    source = once(source, '''            streamdetails = await self._request_streamdetails(candidates, media_item.media_type)''', '''            if required_provider is not None:
                candidates = [(mapping, provider) for mapping, provider in candidates
                              if mapping.provider_domain == required_provider
                              and provider.domain == required_provider]
            streamdetails = await self._request_streamdetails(candidates, media_item.media_type)''')
    source = once(source, '''            # work out how to handle radio stream
            await self._resolve_radio_stream_details(streamdetails)''', '''            if required_provider is not None:
                resolved_provider = mass.get_provider(streamdetails.provider, return_unavailable=True)
                if resolved_provider is None or resolved_provider.domain != required_provider:
                    raise MediaNotFoundError("Resolved stream violates required provider")
                self.logger.info("Strict provider resolved: queue=%s item=%s provider=%s",
                                 queue_item.queue_id, queue_item.queue_item_id, resolved_provider.domain)
            # work out how to handle radio stream
            await self._resolve_radio_stream_details(streamdetails)''')
    source = once(source, '''        # the playback intent lives on the details we start from; keep it across a reselection
        initial_streamdetails = queue_item.streamdetails''', '''        required_provider = queue_item.extra_attributes.get("alexa_required_provider_domain")
        if required_provider is not None:
            allow_provider_match = False
            if queue_item.streamdetails:
                cached_provider = self.mass.get_provider(queue_item.streamdetails.provider, return_unavailable=True)
                if cached_provider is None or cached_provider.domain != required_provider:
                    raise MediaNotFoundError("Buffered stream violates required provider")
        # the playback intent lives on the details we start from; keep it across a reselection
        initial_streamdetails = queue_item.streamdetails''')
    source = once(source, '''            if mapping.available
            for provider in self._get_mapping_providers(mapping)
        }''', '''            if mapping.available and (required_provider is None or mapping.provider_domain == required_provider)
            for provider in self._get_mapping_providers(mapping)
            if required_provider is None or provider.domain == required_provider
        }''')
    source = once(source, '''        media_item = queue_item.media_item
        if not isinstance(media_item, Track):
            return set()''', '''        if queue_item.extra_attributes.get("alexa_required_provider_domain") is not None:
            return set()
        media_item = queue_item.media_item
        if not isinstance(media_item, Track):
            return set()''')
    return source


def render(root):
    qb, qa = apply_recovery.render(root)
    ab, aa = apply_diagnostics.render(root)
    lb = verified(root, LOADER, LOADER_BLOB)
    changes = {
        apply_recovery.RELATIVE: (qb, controller_patch(qa)),
        apply_diagnostics.RELATIVE: (ab, audio_patch(aa)),
        LOADER: (lb, loader_patch(lb)),
    }
    for path, (_, after) in changes.items():
        compile(after, str(path), "exec")
    return changes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path)
    parser.add_argument("--diff", action="store_true")
    args = parser.parse_args()
    root = args.source_root or apply_recovery.installed_root()
    changes = render(root)
    for path, (before, after) in changes.items():
        if args.diff:
            print("".join(difflib.unified_diff(before.splitlines(keepends=True),
                after.splitlines(keepends=True), fromfile=f"a/{path}", tofile=f"b/{path}")), end="")
        else:
            (root / path).write_text(after, encoding="utf-8")


if __name__ == "__main__":
    main()
