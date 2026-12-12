"""Explicit opt-in integration with Music Assistant 2.10.15."""
import os
from pathlib import Path

from .grant_store import GrantStore
from .http_adapter import PairingHTTP
from .pairing import PairingRegistry


def make_routes(controller):
    """Called from the native MA server setup; disabled unless explicitly enabled."""
    if os.environ.get("MA_MANAGED_PAIRING_ENABLED") != "1":
        return []
    from music_assistant_models.auth import UserRole
    from music_assistant.controllers.webserver.helpers.auth_middleware import (
        get_authenticated_user, is_request_from_ingress_proxy,
    )

    async def administrator(request):
        # This pilot accepts native bearer authentication over direct TLS only.
        # Do not interpret forwarded identities or provide a second login path.
        if not request.secure or is_request_from_ingress_proxy(request):
            return False
        header = request.headers.get("Authorization", "")
        if not header.lower().startswith("bearer "):
            return False
        user = await get_authenticated_user(request)
        return user is not None and user.role == UserRole.ADMIN

    def snapshot():
        return [{"domain": "ytmusic", "available": provider.available is True}
                for provider in controller.mass.providers if provider.domain == "ytmusic"]

    store = GrantStore(Path(controller.mass.storage_path) / "managed_pairing")
    adapter = PairingHTTP(PairingRegistry(store=store), administrator, snapshot)
    routes = adapter.routes()
    if os.environ.get("MA_MANAGED_DEVICE_ENABLED") == "1":
        from .device_listener import DeviceListener
        controller._managed_device_listener = DeviceListener(adapter)
    if os.environ.get("MA_MANAGED_PAIRING_INGRESS_ENABLED") == "1":
        from .ingress_approval import IngressApproval
        from music_assistant.controllers.webserver.helpers.auth_providers import get_ha_user_role

        async def ingress_administrator(request):
            if not is_request_from_ingress_proxy(request):
                return False
            ha_id = request.headers.get("X-Remote-User-ID")
            if not ha_id or request.headers.get("Authorization"):
                return False
            user = await get_authenticated_user(request)
            # MA roles may be cached; recheck current HA role for every operation.
            return (user is not None and user.role == UserRole.ADMIN
                    and user.enabled is True
                    and await get_ha_user_role(controller.mass, ha_id) == UserRole.ADMIN)

        routes.extend(IngressApproval(adapter, is_request_from_ingress_proxy,
                                     ingress_administrator).routes())
    return routes
