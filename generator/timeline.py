"""Shared clock and diurnal model. Timestamps are relative to `now` at load, so the data always ends 'today'."""
import random
from datetime import datetime, timedelta, timezone

# relative request weight by UTC hour (office hours in central Europe, small tail for remote/other zones)
HOUR_W = [0.2, 0.1, 0.1, 0.1, 0.2, 0.5, 1.5, 4, 7, 8, 8, 7, 5, 7, 8, 8, 7, 5, 3, 2, 1.2, 0.8, 0.5, 0.3]


class Clock:
    def __init__(self, now: datetime | None = None, days: int = 30):
        now = now or datetime.now(timezone.utc)
        self.now = now.replace(minute=0, second=0, microsecond=0)
        self.days = days

    def day_start(self, off: int) -> datetime:
        """00:00 UTC of the day `off` days before today (off=0 is today)."""
        d = (self.now - timedelta(days=off)).replace(hour=0)
        return d

    def is_workday(self, off: int) -> bool:
        return self.day_start(off).weekday() < 5

    def is_weekend(self, off: int) -> bool:
        return not self.is_workday(off)

    def ts(self, rng: random.Random, off: int, hour: int | None = None) -> datetime | None:
        """A random timestamp on day `off`, diurnally weighted. Returns None if it would fall after `now`."""
        h = hour if hour is not None else rng.choices(range(24), HOUR_W)[0]
        t = self.day_start(off) + timedelta(hours=h, minutes=rng.randint(0, 59), seconds=rng.randint(0, 59))
        return t if t <= self.now else None


def poisson(rng: random.Random, lam: float) -> int:
    if lam <= 0:
        return 0
    if lam > 30:  # normal approximation, fine for a demo generator
        return max(0, int(rng.gauss(lam, lam ** 0.5) + 0.5))
    import math
    L, k, p = math.exp(-lam), 0, 1.0
    while True:
        k += 1
        p *= rng.random()
        if p <= L:
            return k - 1
