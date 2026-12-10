"""Short-lived, explicit pairing challenges for verified Alexa requests.

A code is spoken only on the originating Echo; an authenticated administrator
selects its physical MA player and enters the code. Never infer identity from
stream recency or bind an unpaired Echo to another room's stream.
"""
from collections import OrderedDict
from secrets import randbelow
from threading import RLock
from time import monotonic

TTL = 300
CAPACITY = 128


class PairingChallenges:
    def __init__(self, clock=monotonic):
        self._clock = clock
        self._lock = RLock()
        self._pending = OrderedDict()

    def _prune(self):
        now = self._clock()
        for code, (device, expires) in list(self._pending.items()):
            if expires <= now:
                self._pending.pop(code, None)

    def issue(self, device_id):
        if not isinstance(device_id, str) or not device_id or len(device_id) > 1024:
            return None
        with self._lock:
            self._prune()
            for code, (device, _) in self._pending.items():
                if device == device_id:
                    return code
            while len(self._pending) >= CAPACITY:
                self._pending.popitem(last=False)
            while True:
                code = f"{randbelow(1000000):06d}"
                if code not in self._pending:
                    break
            self._pending[code] = (device_id, self._clock() + TTL)
            return code

    def redeem(self, code, player_id, bind):
        """Consume once, only after an atomic validated mapping succeeds."""
        if not isinstance(code, str) or len(code) != 6 or not code.isascii() or not code.isdigit():
            return False
        with self._lock:
            self._prune()
            entry = self._pending.get(code)
            if not entry or not bind(entry[0], player_id):
                return False
            self._pending.pop(code, None)
            return True


challenges = PairingChallenges()
