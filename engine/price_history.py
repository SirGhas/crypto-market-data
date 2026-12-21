"""Minimum contiguous, aligned suffix required by a price consumer."""


def has_history(candles, interval, count, time_key="t"):
    if not isinstance(candles, list) or len(candles) < count:
        return False
    tail = candles[-count:]
    times = [c.get(time_key) if isinstance(c, dict) else None for c in tail]
    if any(type(t) is not int or t % interval for t in times):
        return False
    return all(b - a == interval for a, b in zip(times, times[1:]))
