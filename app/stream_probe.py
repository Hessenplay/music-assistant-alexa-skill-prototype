"""Non-consuming HTTP HEAD validation. Never open a second audio stream."""
import requests

ERROR_CODES = frozenset(("unauthorized", "ma_not_found", "stream_busy",
                         "upstream_status", "upstream_unreachable", "upstream_redirect"))


def probe_stream(url, head=None):
    if head is None:
        head = requests.head
    try:
        with head(url, allow_redirects=False, timeout=(2, 3)) as response:
            status = response.status_code
            reason = response.headers.get("X-MA-Bridge-Error")
            if reason not in ERROR_CODES:
                reason = "http_status"
            if not 200 <= status < 300:
                return False, status, reason
            mime = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
            if mime in ("audio/flac", "audio/x-flac"):
                return False, status, "unsupported_codec"
            return True, status, "ok"
    except requests.RequestException:
        return False, None, "transport_error"
