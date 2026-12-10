"""Process-local overlapping voice playback admission with uncertain cooldown."""
from threading import RLock
from time import monotonic
from uuid import uuid4

class PlaybackClaims:
    def __init__(self, clock=monotonic, capacity=256, cooldown=15):
        self.clock, self.capacity, self.cooldown = clock, capacity, cooldown
        self.lock = RLock()
        self.pending = {}

    def claim(self, target, members):
        keys = frozenset((target, *members))
        if not target or not members or any(not isinstance(k,str) or not k for k in keys):
            return None
        with self.lock:
            now = self.clock()
            self.pending = {k:v for k,v in self.pending.items() if v[1] is None or v[1] > now}
            if keys.intersection(self.pending) or len(keys)+len(self.pending)>self.capacity:
                return None
            lease = uuid4().hex
            for key in keys:
                self.pending[key] = (lease,None)
            return lease

    def finish(self, lease, uncertain=False):
        with self.lock:
            expiry = self.clock()+self.cooldown
            for key,value in tuple(self.pending.items()):
                if value[0] == lease:
                    if uncertain:
                        self.pending[key] = (lease,expiry)
                    else:
                        del self.pending[key]

claims = PlaybackClaims()
