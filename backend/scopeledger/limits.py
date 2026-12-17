"""Bounded process-local request throttling. Use shared gateway limits at scale."""
from collections import defaultdict, deque
from threading import Lock
from time import monotonic
from fastapi import HTTPException

class WindowLimiter:
    def __init__(self, seconds=60, max_keys=4096):
        self.seconds=seconds
        self.max_keys=max_keys
        self.hits=defaultdict(deque)
        self.lock=Lock()

    def check(self,key,limit):
        now=monotonic()
        with self.lock:
            if key not in self.hits and len(self.hits)>=self.max_keys:
                for k in list(self.hits):
                    if not self.hits[k] or self.hits[k][-1]<=now-self.seconds:del self.hits[k]
                if len(self.hits)>=self.max_keys:
                    raise HTTPException(429,"Request limit reached; retry later",headers={"Retry-After":str(self.seconds)})
            times=self.hits[key]
            while times and times[0]<=now-self.seconds:times.popleft()
            if len(times)>=limit:
                raise HTTPException(429,"Request limit reached; retry later",headers={"Retry-After":str(self.seconds)})
            times.append(now)
