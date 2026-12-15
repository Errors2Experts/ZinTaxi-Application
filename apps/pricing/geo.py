"""Small geometry helpers (no external dependency)."""
import math


def haversine_km(lat1, lng1, lat2, lng2):
    r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = p2 - p1
    dl = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def bearing_deg(lat1, lng1, lat2, lng2):
    """Compass bearing 0-360 from point 1 to point 2 (used to rotate the taxi icon)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lng2 - lng1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def move_towards(lat1, lng1, lat2, lng2, distance_km):
    """Point `distance_km` along the straight line from 1 to 2 (stops at 2)."""
    total = haversine_km(lat1, lng1, lat2, lng2)
    if total <= distance_km or total == 0:
        return lat2, lng2
    f = distance_km / total
    return lat1 + (lat2 - lat1) * f, lng1 + (lng2 - lng1) * f


def point_in_polygon(lat, lng, polygon):
    """Ray-casting test. polygon = [(lat, lng), ...]."""
    inside = False
    n = len(polygon)
    j = n - 1
    for i in range(n):
        yi, xi = polygon[i]
        yj, xj = polygon[j]
        if (yi > lat) != (yj > lat) and lng < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi:
            inside = not inside
        j = i
    return inside


def polyline_length_km(points):
    return sum(haversine_km(*points[i], *points[i + 1]) for i in range(len(points) - 1))


def sample_polyline(points, step_km=0.25):
    """Yield points roughly every step_km along a polyline [(lat, lng), ...]."""
    if not points:
        return
    yield points[0]
    carry = 0.0
    for a, b in zip(points, points[1:]):
        seg = haversine_km(*a, *b)
        if seg == 0:
            continue
        d = step_km - carry
        while d <= seg:
            f = d / seg
            yield (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f)
            d += step_km
        carry = seg - (d - step_km)
    yield points[-1]
