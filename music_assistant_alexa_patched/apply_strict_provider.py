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
INSTANCE_KEY = "alexa_required_provider_instance"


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
        return {"contract": 1, "ready": False, "mode": "provider_domain_and_instance",
                "command": "player_queues/play_media_strict",
                "media_types": ["track", "radio", "podcast_episode", "album", "playlist", "podcast"]}

    @api_command("player_queues/play_media_strict", required_scope=Scope.QUEUES_CONTROL)
    async def play_media_strict(self, queue_id: str, media: str, required_provider: str,
                                contract: int) -> None:
        """Separate command: old servers cannot silently ignore the strict argument."""
        if type(contract) is not int or contract != 1:
            raise InvalidDataError("Unsupported strict provider contract")
        # Experimental build is never enabled for the public bridge.
        if not self.strict_provider_capabilities()["ready"]:
            raise InvalidCommand("Strict provider contract is not ready")
        if not required_provider or not isinstance(media, str):
            raise InvalidDataError("Strict provider and URI required")
        await self.play_media(queue_id, media, option=QueueOption.REPLACE,
                              required_provider=required_provider)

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
            if not self.strict_provider_capabilities()["ready"]:
                raise InvalidCommand("Strict provider contract is not ready")
            # Experimental v1: explicit replacement, exact provider URI, finite containers.
            if (not isinstance(required_provider, str) or not required_provider
                    or len(required_provider) > 80
                    or required_provider != required_provider.strip().lower()
                    or not isinstance(media, str) or option != QueueOption.REPLACE
                    or radio_mode or start_item is not None or sort_by is not None):
                raise InvalidDataError("Invalid strict provider request")
            media_type, _, _ = await parse_uri(media)
            if media_type not in (MediaType.TRACK, MediaType.RADIO, MediaType.PODCAST_EPISODE,
                                  MediaType.ALBUM, MediaType.PLAYLIST, MediaType.PODCAST):
                raise InvalidDataError("Strict provider media type not supported")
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
    source = once(source, "import random\n", "import random\nfrom copy import deepcopy\n")
    source = once(source, "from music_assistant.helpers.compare import compare_item_ids\n", "from music_assistant.helpers.compare import compare_item_ids\nfrom music_assistant.helpers.uri import parse_uri\n")
    source = once(source, '''    @handle_play_action
    async def _handle_play_media(''', '''    async def _strict_source(self, uri, required_provider):
        """Resolve the selected provider URI directly, not a merged library object."""
        kind, provider_id, item_id = await parse_uri(uri)
        user = get_current_user()
        if provider_id == required_provider:
            # A domain-only URI cannot choose arbitrarily between two permitted accounts.
            eligible = [p for p in self.mass.music.providers if p.domain == required_provider
                        and p.available and (not user or not user.provider_filter
                        or p.instance_id in user.provider_filter)]
            if len(eligible) != 1:
                raise InvalidDataError("Strict provider account is not unique")
            provider = eligible[0]
        else:
            provider = self.mass.get_provider(provider_id)
        if (not isinstance(provider, MusicProvider) or not provider.available
                or provider.domain != required_provider
                or provider_id not in (provider.instance_id, provider.domain)
                or (user and user.provider_filter and provider.instance_id not in user.provider_filter)):
            raise MediaNotFoundError("Required provider unavailable or not permitted")
        getters = {
            MediaType.TRACK: provider.get_track, MediaType.RADIO: provider.get_radio,
            MediaType.PODCAST_EPISODE: provider.get_podcast_episode,
            MediaType.ALBUM: provider.get_album, MediaType.PLAYLIST: provider.get_playlist,
            MediaType.PODCAST: provider.get_podcast,
        }
        if kind not in getters:
            raise InvalidDataError("Unsupported strict media type")
        item = deepcopy(await getters[kind](item_id))
        if (item.media_type != kind or not item.available or item.item_id != item_id
                or is_dynamic_source(item) or not any(
                    m.available and m.provider_domain == required_provider
                    and m.provider_instance == provider.instance_id and m.item_id == item_id
                    for m in item.provider_mappings)):
            raise MediaNotFoundError("Selected provider item unavailable")
        return item, provider

    async def _strict_expand(self, media_item, provider, userid, start_from_beginning):
        """Fetch the selected edition/account directly; reject incomplete known batches."""
        kind = media_item.media_type
        limit = 5000
        if kind == MediaType.ALBUM:
            items = list(await provider.get_album_tracks(media_item.item_id))
            items.sort(key=lambda x: (x.disc_number, x.track_number))
        elif kind == MediaType.PLAYLIST:
            items = []
            for page in range(500):
                batch = list(await provider.get_playlist_tracks(media_item.item_id, page=page))
                if not batch:
                    break
                items.extend(batch)
                if len(items) > limit:
                    raise InvalidDataError("Strict playlist exceeds limit")
            else:
                raise InvalidDataError("Strict playlist pagination exceeds limit")
        elif kind == MediaType.PODCAST:
            items = []
            async for episode in provider.get_podcast_episodes(media_item.item_id):
                items.append(episode)
                if len(items) > limit:
                    raise InvalidDataError("Strict podcast exceeds limit")
            items.sort(key=lambda x: x.position)
        else:
            items = [media_item]
        if not items or len(items) > limit:
            raise MediaNotFoundError("No complete strict provider batch")
        result = []
        for original in items:
            item = deepcopy(original)
            if (item.media_type not in (MediaType.TRACK, MediaType.RADIO, MediaType.PODCAST_EPISODE)
                    or not item.available or is_dynamic_source(item)):
                raise MediaNotFoundError("Strict batch contains unavailable or unsupported item")
            mappings = {m for m in item.provider_mappings if m.available
                        and m.provider_domain == provider.domain
                        and m.provider_instance == provider.instance_id}
            if not mappings:
                raise MediaNotFoundError("Strict batch contains item without required mapping")
            item.provider_mappings = mappings
            result.append(item)
        if kind in (MediaType.PODCAST, MediaType.PODCAST_EPISODE):
            # Preserve episode resume semantics without consulting other provider mappings.
            start = 0
            if kind == MediaType.PODCAST and not start_from_beginning:
                for index, episode in enumerate(result):
                    played, position = await self.mass.music.get_resume_position(episode, userid=userid)
                    if not played:
                        start = index
                        episode.fully_played = False
                        episode.resume_position_ms = position
                        break
                else:
                    result[0].fully_played = False
                    result[0].resume_position_ms = 0
            else:
                await self._media_resolver._set_episode_resume_point(result[0], userid, start_from_beginning)
            result = result[start:]
        return result

    @handle_play_action
    async def _handle_play_media(''')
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
    source = once(source, '''                    if isinstance(item, str):
                        media_item = await self.mass.music.get_item_by_uri(item)''', '''                    if required_provider is not None:
                        media_item, strict_provider = await self._strict_source(item, required_provider)
                    elif isinstance(item, str):
                        media_item = await self.mass.music.get_item_by_uri(item)''')
    source = once(source, '''                    # handle default enqueue option if needed''', '''                    if required_provider is not None and (
                        media_item.media_type not in (MediaType.TRACK, MediaType.RADIO, MediaType.PODCAST_EPISODE,
                                                      MediaType.ALBUM, MediaType.PLAYLIST, MediaType.PODCAST)
                        or isinstance(media_item, BrowseFolder) or is_dynamic_source(media_item)
                    ):
                        raise InvalidDataError("Unsupported strict provider media")
                    # handle default enqueue option if needed''')
    source = once(source, '''                        resolved_items = await self._media_resolver._resolve_media_items(
                            media_item,''', '''                        if required_provider is not None:
                            resolved_items = await self._strict_expand(media_item, strict_provider,
                                                                      playback_userid, start_from_beginning)
                        else:
                            resolved_items = await self._media_resolver._resolve_media_items(
                            media_item,''')
    source = once(source, '''                except (MusicAssistantError, ZeroDivisionError) as err:
                    self.logger.warning("Skipping %s: %s", item, err)''', '''                except (MusicAssistantError, ZeroDivisionError) as err:
                    if required_provider is not None:
                        raise
                    self.logger.warning("Skipping %s: %s", item, err)''')
    source = once(source, '''        # the request resolved in time, so the queue plays for this user from here on''', '''        strict_items = None
        if required_provider is not None:
            if not media_items or any(is_dynamic_source(x) for x in source_items):
                raise MediaNotFoundError("Strict provider request did not resolve a finite batch")
            strict_items = [build_queue_item(queue_id, cast("PlayableMediaItemType", x))
                            for x in media_items if x and x.available]
            if len(strict_items) != len(media_items):
                raise MediaNotFoundError("Strict provider batch is incomplete")
            for queue_item in strict_items:
                queue_item.extra_attributes["alexa_required_provider_domain"] = required_provider
                queue_item.extra_attributes["alexa_required_provider_instance"] = strict_provider.instance_id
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
    source = once(source, '''        if queue_item.media_item and isinstance(queue_item.media_item, Track):
            album = queue_item.media_item.album''', '''        if (queue_item.media_item and isinstance(queue_item.media_item, Track)
                and queue_item.extra_attributes.get("alexa_required_provider_domain") is None):
            album = queue_item.media_item.album''')
    source = once(source, '''        last_item = queue_data.items[-1]
        if last_item.media_type in AUTOPLAY_EXCLUDED_MEDIA_TYPES:''', '''        last_item = queue_data.items[-1]
        if last_item.extra_attributes.get("alexa_required_provider_domain") is not None:
            return
        if last_item.media_type in AUTOPLAY_EXCLUDED_MEDIA_TYPES:''')
    # A refill started before the strict replacement must not append to its tail.
    source = once(source, '''        await self.load(
            queue_id,
            [build_queue_item(queue_id, next_item)],''', '''        if not queue_data.items or queue_data.items[-1] is not last_item:
            return
        if last_item.extra_attributes.get("alexa_required_provider_domain") is not None:
            return
        await self.load(
            queue_id,
            [build_queue_item(queue_id, next_item)],''')
    source = once(source, '''        mode = self._autoplay.resolve_mode(queue_id)''', '''        original_tail = queue_data.items[-1] if queue_data.items else None
        if original_tail is not None and original_tail.extra_attributes.get("alexa_required_provider_domain") is not None:
            return
        mode = self._autoplay.resolve_mode(queue_id)''')
    source = once(source, '''        await self.load(
            queue_id,
            queue_items,
            insert_at_index=len(queue_data.items) + 1,
        )

    async def _strict_source''', '''        if not queue_data.items or queue_data.items[-1] is not original_tail:
            return
        if original_tail.extra_attributes.get("alexa_required_provider_domain") is not None:
            return
        await self.load(
            queue_id,
            queue_items,
            insert_at_index=len(queue_data.items) + 1,
        )

    async def _strict_source''')
    return source


def audio_patch(source):
    source = once(source, '''        excluded_provider_instances = excluded_provider_instances or set()
        time_start = time.time()''', '''        excluded_provider_instances = excluded_provider_instances or set()
        required_provider = queue_item.extra_attributes.get("alexa_required_provider_domain")
        required_instance = queue_item.extra_attributes.get("alexa_required_provider_instance")
        if required_provider is not None:
            # Resolve actual instance identity, including unavailable instances.
            if queue_item.streamdetails:
                cached_provider = mass.get_provider(queue_item.streamdetails.provider, return_unavailable=True)
                if cached_provider is None or (cached_provider.domain != required_provider or (required_instance and cached_provider.instance_id != required_instance)):
                    raise MediaNotFoundError("Cached stream violates required provider")
        time_start = time.time()''')
    source = once(source, '''            streamdetails = await self._request_streamdetails(candidates, media_item.media_type)''', '''            if required_provider is not None:
                candidates = [(mapping, provider) for mapping, provider in candidates
                              if mapping.provider_domain == required_provider
                              and provider.domain == required_provider
                              and (not required_instance or (provider.instance_id == required_instance
                                   and mapping.provider_instance == required_instance))]
            streamdetails = await self._request_streamdetails(candidates, media_item.media_type)''')
    source = once(source, '''            # work out how to handle radio stream
            await self._resolve_radio_stream_details(streamdetails)''', '''            if required_provider is not None:
                resolved_provider = mass.get_provider(streamdetails.provider, return_unavailable=True)
                if resolved_provider is None or (resolved_provider.domain != required_provider or (required_instance and resolved_provider.instance_id != required_instance)):
                    raise MediaNotFoundError("Resolved stream violates required provider")
                self.logger.info("Strict provider resolved: queue=%s item=%s provider=%s",
                                 queue_item.queue_id, queue_item.queue_item_id, resolved_provider.domain)
            # work out how to handle radio stream
            await self._resolve_radio_stream_details(streamdetails)''')
    source = once(source, '''        # the playback intent lives on the details we start from; keep it across a reselection
        initial_streamdetails = queue_item.streamdetails''', '''        required_provider = queue_item.extra_attributes.get("alexa_required_provider_domain")
        required_instance = queue_item.extra_attributes.get("alexa_required_provider_instance")
        if required_provider is not None:
            allow_provider_match = False
            if queue_item.streamdetails:
                cached_provider = self.mass.get_provider(queue_item.streamdetails.provider, return_unavailable=True)
                if cached_provider is None or (cached_provider.domain != required_provider or (required_instance and cached_provider.instance_id != required_instance)):
                    raise MediaNotFoundError("Buffered stream violates required provider")
        # the playback intent lives on the details we start from; keep it across a reselection
        initial_streamdetails = queue_item.streamdetails''')
    source = once(source, '''            if mapping.available
            for provider in self._get_mapping_providers(mapping)
        }''', '''            if mapping.available and (required_provider is None or (mapping.provider_domain == required_provider
                and (not required_instance or mapping.provider_instance == required_instance)))
            for provider in self._get_mapping_providers(mapping)
            if required_provider is None or (provider.domain == required_provider
                and (not required_instance or provider.instance_id == required_instance))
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
