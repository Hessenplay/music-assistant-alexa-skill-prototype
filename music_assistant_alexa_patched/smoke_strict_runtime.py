"""Black-box smoke against a fresh, isolated MA process; no real providers or devices."""
import asyncio
import os
import secrets
from pathlib import Path
import aiohttp

BASE="http://127.0.0.1:8095"
TOKEN=Path("/tmp/strict-runtime-token")
CAP="player_queues/strict_provider_capabilities"
PLAY="player_queues/play_media_strict"

async def call(ws, command, **args):
    mid=secrets.token_hex(12)
    await ws.send_json({"message_id":mid,"command":command,"args":args})
    async with asyncio.timeout(15):
        while True:
            msg=await ws.receive_json()
            if msg.get("message_id")==mid:
                return msg

async def main():
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as session:
        for i in range(90):
            try:
                async with session.get(BASE+"/auth/providers") as response:
                    if response.status==200:
                        break
            except (aiohttp.ClientError,TimeoutError):
                pass
            await asyncio.sleep(2)
        else:
            raise RuntimeError("Isolated MA did not start")
        if not TOKEN.exists():
            async with session.post(BASE+"/setup",json={"username":"ci-admin",
                    "password":secrets.token_urlsafe(24),"device_name":"isolated-ci"}) as response:
                assert response.status==200, "Fresh MA setup failed"
                result=await response.json()
                assert result.get("success") and result.get("token")
                TOKEN.write_text(result["token"])
                TOKEN.chmod(0o600)
        async with session.ws_connect(BASE+"/ws") as ws:
            await ws.receive_json(timeout=10)
            unauth=await call(ws,CAP)
            assert "error_code" in unauth, "Unauthenticated capability allowed"
            auth=await call(ws,"auth",token=TOKEN.read_text())
            assert auth.get("result"), "Authentication failed"
            result=await call(ws,CAP)
            capability=result.get("result")
            assert isinstance(capability,dict), "Capability command failed"
            assert capability["contract"]==1 and capability["ready"] is False
            assert capability["mode"]=="provider_domain_and_instance"
            assert capability["command"]==PLAY
            blocked=await call(ws,PLAY,queue_id="nonexistent-ci",media="spotify://track/test",
                               required_provider="spotify",contract=1)
            assert "error_code" in blocked, "Experimental mutation unexpectedly allowed"
            assert "not ready" in str(blocked.get("details","")).lower(), "Readiness gate was not reached"
            print("Authenticated websocket smoke: capability registered; unauthorized access and experimental mutation rejected")

if __name__=="__main__":
    asyncio.run(main())
