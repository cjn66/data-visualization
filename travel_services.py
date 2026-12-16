"""深圳行程的地点模型和本地距离计算。"""

from dataclasses import dataclass
from math import asin, cos, radians, sin, sqrt


@dataclass(frozen=True)
class Place:
    id: str
    name: str
    district: str
    category: str
    longitude: float
    latitude: float

    @property
    def coordinate(self):
        return self.longitude, self.latitude


def haversine_km(start, end):
    lon1, lat1 = map(radians, start)
    lon2, lat2 = map(radians, end)
    a = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return 6371.0088 * 2 * asin(sqrt(min(a, 1.0)))


def offline_itinerary(places, days):
    if not 1 <= days <= len(places):
        raise ValueError("行程天数须介于 1 与地点数之间。")
    queue = list(places)
    ordered = [queue.pop(0)]
    while queue:
        origin = ordered[-1].coordinate
        closest = min(queue, key=lambda place: haversine_km(origin, place.coordinate))
        queue.remove(closest)
        ordered.append(closest)

    per_day, remainder = divmod(len(ordered), days)
    cursor = 0
    plan = []
    for day in range(days):
        count = per_day + int(day < remainder)
        plan.append([{"id": place.id, "reason": "按地点间直线距离组织顺序。"} for place in ordered[cursor:cursor + count]])
        cursor += count
    return plan
