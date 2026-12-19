import asyncio, random
from datetime import date
import httpx
class WorkCalendar:
    def __init__(self,client): self.client=client; self.cache={}
    async def is_working(self,day:date):
        if day in self.cache: return self.cache[day],False
        stale=False
        for attempt in range(3):
            try:
                response=await self.client.get("/"+day.strftime("%Y%m%d"))
                response.raise_for_status()
                value=response.text.strip()
                if value not in ("0","1"): raise ValueError("invalid calendar response")
                self.cache[day]=value=="0"
                return self.cache[day],False
            except (httpx.TimeoutException,httpx.TransportError,httpx.HTTPStatusError,ValueError):
                if attempt<2: await asyncio.sleep(.1*(2**attempt)+random.random()*.05)
        stale=True
        return day.weekday()<5,stale
