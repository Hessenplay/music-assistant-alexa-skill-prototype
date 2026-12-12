"""Experimental aiohttp adapter, not registered in production.

The caller supplies the real MA administrator authenticator and a redacted
provider snapshot function. No request parameter can grant administrator rights.
Only direct TLS is accepted; forwarded headers never establish trust.
"""
from collections import deque
from pathlib import Path
import asyncio
import time

from aiohttp import web
if __package__:
    from .pairing import SCOPE
else:
    from pairing import SCOPE

PREFIX = "/managed-music/v1"
LIMIT = 4096


def response(payload, status=200):
    return web.json_response(payload, status=status, headers={
        "Cache-Control": "no-store",
        "Pragma": "no-cache",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
    })


class PairingHTTP:
    def __init__(self, registry, authenticate_admin, snapshot):
        self.registry = registry
        self.authenticate_admin = authenticate_admin
        self.snapshot = snapshot
        self.requests = deque()

    def routes(self):
        return [("GET", PREFIX + "/admin", self.admin_page),
                ("GET", PREFIX + "/admin.js", self.admin_script)] + [("POST", PREFIX + "/" + action, handler) for action, handler in (
            ("start", self.start), ("approve", self.approve),
            ("poll", self.poll), ("status", self.status), ("revoke", self.revoke),
        )]

    async def _admin_asset(self, request, filename, content_type):
        # The static page contains no account or pairing state. All operations
        # still require native server-validated administrator authentication.
        if not request.secure or request.query_string:
            return response({"state": "forbidden"}, 403)
        if request.headers.get("Origin") not in (None, "https://" + request.host):
            return response({"state": "forbidden"}, 403)
        return web.Response(body=Path(__file__).with_name(filename).read_bytes(),
                            content_type=content_type, headers={
            "Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY",
            "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
        })

    async def admin_page(self, request):
        return await self._admin_asset(request, "admin.html", "text/html")

    async def admin_script(self, request):
        return await self._admin_asset(request, "admin.js", "application/javascript")

    async def preflight(self, request):
        if not request.secure:
            return response({"state": "https_required"}, 403)
        if request.query_string:
            return response({"state": "invalid_request"}, 400)
        origin = request.headers.get("Origin")
        if origin is not None and origin != "https://" + request.host:
            return response({"state": "forbidden"}, 403)
        now = time.monotonic()
        while self.requests and self.requests[0] <= now - 60:
            self.requests.popleft()
        if len(self.requests) >= 240:
            return response({"state": "rate_limited"}, 429)
        self.requests.append(now)
        if request.content_type != "application/json" or request.content_length is None or request.content_length > LIMIT:
            return response({"state": "invalid_request"}, 400)
        return None

    async def dispatch(self, request, keys, operation, *, admin=False):
        if (error := await self.preflight(request)) is not None:
            return error
        try:
            if admin:
                # The authenticator must use MA's existing trusted server context.
                if await self.authenticate_admin(request) is not True:
                    return response({"state": "forbidden"}, 403)
            data = await request.json()
            if not isinstance(data, dict) or set(data) != keys:
                return response({"state": "invalid_request"}, 400)
            result = await operation(data) if asyncio.iscoroutinefunction(operation) else await asyncio.to_thread(operation, data)
        except (ValueError, TypeError):
            return response({"state": "invalid_request"}, 400)
        except Exception:
            return response({"state": "unavailable"}, 503)
        code = {"unauthorized": 401, "forbidden": 403, "rate_limited": 429,
                "slow_down": 429, "invalid_or_expired": 400}.get(result.get("state"), 200)
        return response(result, code)

    async def start(self, request):
        return await self.dispatch(request, set(), lambda _: self.registry.start())

    async def approve(self, request):
        def approve(data):
            if data["confirm_scope"] != SCOPE:
                return {"state": "forbidden"}
            return self.registry.approve(data["user_code"], administrator=True)
        return await self.dispatch(request, {"user_code", "confirm_scope"}, approve, admin=True)

    async def poll(self, request):
        return await self.dispatch(request, {"device_secret"},
                                   lambda data: self.registry.poll(data["device_secret"]))

    async def status(self, request):
        # The scoped capability is not an MA bearer token. No use in generic APIs.
        capability = request.headers.get("X-Managed-Capability", "")
        async def status(_):
            if not await asyncio.to_thread(self.registry.allows, capability, SCOPE):
                return {"state": "unauthorized"}
            # Capture MA-owned provider state on its event loop. Only the redacted
            # snapshot crosses into the worker for the second revocation check.
            snapshot = self.snapshot()
            return await asyncio.to_thread(self.registry.status, capability, snapshot)
        return await self.dispatch(request, set(), status)

    async def revoke(self, request):
        def revoke(data):
            grant_id = data["grant_id"]
            if not isinstance(grant_id, str) or len(grant_id) != 32 or any(c not in "0123456789abcdef" for c in grant_id):
                return {"state": "invalid_or_expired"}
            return self.registry.revoke(grant_id, administrator=True)
        return await self.dispatch(request, {"grant_id"}, revoke, admin=True)
