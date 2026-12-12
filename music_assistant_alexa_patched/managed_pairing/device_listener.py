"""Dedicated TLS listener, exposing only the scoped device protocol."""
import ipaddress
import os
import ssl
from aiohttp import web
from .http_adapter import PREFIX

DEVICE_PORT = 8449

class DeviceListener:
    def __init__(self, adapter):
        self.adapter = adapter
        self.runner = None

    async def start(self, host, port, cert, key):
        if self.runner is not None:
            raise RuntimeError("Device listener already running")
        # No wildcard listeners, no DNS ambiguity and no plaintext fallback.
        address = ipaddress.ip_address(host)
        if address.is_unspecified or address.is_multicast:
            raise ValueError("Explicit unicast bind address required")
        if type(port) is not int or not 1024 <= port <= 65535:
            raise ValueError("Invalid device listener port")
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(cert, key)
        app = web.Application(client_max_size=4096)
        for action in ("start", "poll", "status"):
            app.router.add_post(PREFIX + "/" + action, getattr(self.adapter, action))
        runner = web.AppRunner(app, access_log=None, shutdown_timeout=5)
        try:
            await runner.setup()
            site = web.TCPSite(runner, host, port, ssl_context=context)
            await site.start()
        except BaseException:
            await runner.cleanup()
            raise
        self.runner = runner

    async def close(self):
        if self.runner is not None:
            runner, self.runner = self.runner, None
            await runner.cleanup()

async def start_device_listener(controller):
    listener = getattr(controller, "_managed_device_listener", None)
    if listener is None:
        return
    try:
        await listener.start(os.environ["MA_MANAGED_DEVICE_BIND"],
                             int(os.environ.get("MA_MANAGED_DEVICE_PORT", str(DEVICE_PORT))),
                             os.environ["MA_MANAGED_DEVICE_CERT"],
                             os.environ["MA_MANAGED_DEVICE_KEY"])
        controller.logger.info("Managed pairing dedicated TLS listener started")
    except Exception as error:
        # This optional feature cannot take down MA or leak certificate paths.
        controller.logger.error("Managed pairing TLS listener unavailable (%s)", type(error).__name__)

async def close_device_listener(controller):
    listener = getattr(controller, "_managed_device_listener", None)
    if listener is not None:
        await listener.close()
        controller._managed_device_listener = None
