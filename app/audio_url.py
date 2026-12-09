"""Normalize Music Assistant's audio format before signing its stream URL."""
from urllib.parse import parse_qsl, urlsplit, urlunsplit


def normalize_audio_url(url):
    if not isinstance(url, str):
        return url
    parsed = urlsplit(url)
    # Signed capabilities are immutable, even when they refer to FLAC.
    if any(key == "_ma_bridge_sig" for key, _ in parse_qsl(parsed.query, keep_blank_values=True)):
        return url
    route = parsed.path.lstrip("/").split("/", 1)[0]
    if (parsed.scheme in ("http", "https") and route in
            ("single", "flow", "source", "announcement", "ugp", "pluginsource")
            and parsed.path.lower().endswith(".flac")):
        return urlunsplit(parsed._replace(path=parsed.path[:-5] + ".mp3"))
    return url
