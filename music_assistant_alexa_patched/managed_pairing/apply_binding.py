"""Prepare the opt-in MA routes in an isolated 2.10.15 image, never at runtime."""
import hashlib
from pathlib import Path
import shutil
import sys

EXPECTED = "90170014e8c358fae5c62812354a1dc30c764262"
ANCHOR = '        await self.auth.setup()\n'
INSERT = ('        from .managed_pairing.ma_binding import make_routes\n'
          '        routes.extend(make_routes(self))\n')


def patch_controller(data):
    digest = hashlib.sha1(f"blob {len(data)}\0".encode() + data, usedforsecurity=False).hexdigest()
    if digest != EXPECTED:
        raise ValueError("Unexpected upstream Music Assistant controller")
    source = data.decode()
    if source.count(ANCHOR) != 1:
        raise ValueError("Unexpected route registration anchor")
    result = source.replace(ANCHOR, ANCHOR + INSERT, 1)
    compile(result, "controller.py", "exec")
    return result


def install(target):
    target = Path(target)
    result = patch_controller((target / "controller.py").read_bytes())
    destination = target / "managed_pairing"
    destination.mkdir(exist_ok=False)
    (destination / "__init__.py").write_text("")
    for name in ("pairing.py", "grant_store.py", "http_adapter.py", "ma_binding.py", "admin.html", "admin.js", "ingress_approval.py", "ingress.html", "ingress.js"):
        shutil.copyfile(Path(__file__).with_name(name), destination / name)
    (target / "controller.py").write_text(result)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Pass the upstream webserver package directory in a test image")
    install(sys.argv[1])
