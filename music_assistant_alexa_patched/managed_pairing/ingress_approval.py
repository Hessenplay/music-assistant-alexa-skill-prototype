"""Native HA ingress approval, separate from the direct TLS device API."""
from pathlib import Path
import os
import ipaddress
import stat
from aiohttp import web
from .http_adapter import response, PREFIX
from .pairing import SCOPE

class IngressApproval:
    def __init__(self, adapter, is_ingress, administrator):
        self.adapter = adapter
        self.is_ingress = is_ingress
        self.administrator = administrator

    def routes(self):
        prefix = PREFIX + "/ingress"
        return [("GET", prefix + "/admin", self.page),
                ("GET", prefix + "/admin.js", self.script),
                ("GET", prefix + "/trust", self.trust),
                ("POST", prefix + "/approve", self.approve),
                ("POST", prefix + "/revoke", self.revoke)]

    async def allowed(self, request):
        if not self.is_ingress(request) or request.query_string:
            return False
        if request.headers.get("Authorization"):
            return False
        try:
            return await self.administrator(request) is True
        except Exception:
            return False

    async def asset(self, request, filename, content_type):
        if not await self.allowed(request):
            return response({"state": "forbidden"}, 403)
        return web.Response(body=Path(__file__).with_name(filename).read_bytes(),
                            content_type=content_type, headers={
            "Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff", "X-Frame-Options": "SAMEORIGIN",
            "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'",
        })

    async def page(self, request):
        return await self.asset(request, "ingress.html", "text/html")

    async def script(self, request):
        return await self.asset(request, "ingress.js", "application/javascript")

    async def trust(self, request):
        if not await self.allowed(request):
            return response({"state":"forbidden"},403)
        if os.environ.get("MA_MANAGED_DEVICE_ENABLED") != "1":
            return response({"state":"unavailable"},404)
        try:
            address = ipaddress.ip_address(os.environ["MA_MANAGED_DEVICE_BIND"])
            host = f"[{address}]" if address.version == 6 else str(address)
            ca = Path(os.environ["MA_MANAGED_DEVICE_CERT"]).with_name("ca.crt")
            if not stat.S_ISREG(ca.lstat().st_mode) or ca.stat().st_size > 8192:
                raise ValueError("Invalid public CA")
            pem = ca.read_text()
            if "PRIVATE KEY" in pem or pem.count("-----BEGIN CERTIFICATE-----") != 1:
                raise ValueError("Invalid public CA")
            return response({"MA_PAIRING_ORIGIN":f"https://{host}:8449","MA_PAIRING_CA":pem})
        except (OSError,ValueError,KeyError):
            return response({"state":"unavailable"},404)

    async def dispatch(self, request, operation):
        # Trust only the native Supervisor peer + ingress socket check, never
        # forwarded identity or scheme headers on the normal listener.
        if not self.is_ingress(request):
            return response({"state": "forbidden"}, 403)
        if request.headers.get("Origin") != "https://" + request.host:
            return response({"state": "forbidden", "reason": "origin_mismatch"}, 403)
        if request.headers.get("Sec-Fetch-Site") != "same-origin":
            return response({"state": "forbidden", "reason": "fetch_site"}, 403)
        if request.headers.get("X-Managed-Approval") != "1":
            return response({"state": "forbidden", "reason": "approval_header"}, 403)
        if (request.query_string or request.content_type != "application/json"
                or request.content_length is None or not 0 <= request.content_length <= 4096):
            return response({"state": "invalid_request"}, 400)
        if not await self.allowed(request):
            return response({"state": "forbidden", "reason": "administrator_required"}, 403)
        try:
            data = await request.json()
            if not isinstance(data, dict):
                return response({"state": "invalid_request"}, 400)
            import asyncio
            if operation == "approve":
                if set(data) != {"user_code", "confirm_scope"} or data["confirm_scope"] != SCOPE:
                    return response({"state": "forbidden"}, 403)
                result = await asyncio.to_thread(self.adapter.registry.approve,
                                                 data["user_code"], administrator=True)
            elif operation == "revoke":
                gid = data.get("grant_id")
                if set(data) != {"grant_id"} or not isinstance(gid, str) or len(gid) != 32 or any(c not in "0123456789abcdef" for c in gid):
                    return response({"state": "invalid_request"}, 400)
                result = await asyncio.to_thread(self.adapter.registry.revoke, gid, administrator=True)
            else:
                return response({"state": "invalid_request"}, 400)
        except (ValueError, TypeError):
            return response({"state": "invalid_request"}, 400)
        except Exception:
            return response({"state": "unavailable"}, 503)
        return response(result, {"forbidden": 403, "invalid_or_expired": 400, "rate_limited": 429}.get(result.get("state"), 200))

    async def approve(self, request):
        return await self.dispatch(request, "approve")

    async def revoke(self, request):
        return await self.dispatch(request, "revoke")
