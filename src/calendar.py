import asyncio
import random

from datetime import date

import httpx

class WorkCalendar:
    def __init__(self, client: httpx.AsyncClient):
        self.client = client
        self.cache: dict[date, bool] = {}

    async def is_working(self, day: date):
        if day in self.cache:
            return self.cache[day], False

        for attempt in range(3):
            try:
                response = await self.client.get(
                    "/" + day.strftime("%Y%m%d")
                )

                response.raise_for_status()

                value = response.text.strip()

                if value not in ("0", "1"):
                    raise ValueError(
                        "Invalid calendar response"
                    )

                self.cache[day] = value == "0"

                return self.cache[day], False

            except httpx.HTTPStatusError as exc:
                # Клиентские ошибки не повторяем.
                if exc.response.status_code < 500:
                    break

            except (
                httpx.TimeoutException,
                httpx.TransportError,
                ValueError,
            ):
                pass

            if attempt < 2:
                delay = (
                    0.1 * (2 ** attempt)
                    + random.random() * 0.05
                )
                await asyncio.sleep(delay)

        return day.weekday() < 5, True
