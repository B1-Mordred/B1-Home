"""Bounded recovery of the four fixed local, read-only service probes."""
import asyncio
import time
from urllib.parse import urlsplit


class Health:
    def __init__(self):
        self.lock=asyncio.Lock()
        self.failures={}
        self.attempts={}
        self.next_try={}
        self.state={}

    @staticmethod
    def allowed(front):
        return not front.remote and not (front.desk and front.desk.policy.stopped)

    async def check(self,front,name,url,headers,catalog=False):
        if name=="search" and not front.research_enabled:
            self.state[name]="disabled"
            return False
        result=await front.probe(url,headers,catalog)
        if not result:
            self.failures[name]=self.failures.get(name,0)+1
            self.state[name]="offline"
            if (self.failures[name]>=2 and time.monotonic()>=self.next_try.get(name,0)
                    and self.allowed(front) and (name!="search" or front.research_enabled)):
                attempts=self.attempts.get(name,0)
                self.attempts[name]=min(4,attempts+1)
                self.next_try[name]=time.monotonic()+min(300,30*2**attempts)
                # Re-resolve the Docker name after container replacement. Never
                # replay a command, user data or a request to an external source.
                target=urlsplit(url)
                connector=getattr(front.http,"connector",None)
                if hasattr(connector,"clear_dns_cache"):
                    connector.clear_dns_cache(target.hostname,target.port)
                try:
                    async with asyncio.timeout(2):
                        result=await front.probe(url,headers,catalog)
                except TimeoutError:
                    pass
                if not result:
                    self.state[name]="retry"
        if result:
            self.state[name]="restored" if self.failures.get(name) else "ready"
            self.failures.pop(name,None)
            self.attempts.pop(name,None)
            self.next_try.pop(name,None)
        return result
