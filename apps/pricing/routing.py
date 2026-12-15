"""Route distance / duration / geometry.

Providers (settings.ROUTING_PROVIDER):
  osrm       free public OSRM server (default, no key)
  google     Google Directions API (Client's key, FDS 7.2)
  haversine  straight line x road factor (works fully offline)

If the chosen provider cannot be reached we silently fall back to haversine so a
booking is never blocked by a third-party outage (FDS 7.6).
"""
import time

import requests
from django.conf import settings

from .geo import haversine_km

_FAIL_UNTIL = 0.0  # simple circuit breaker so an offline server is not retried on every request


def _fallback(plat, plng, dlat, dlng, road_factor):
    km = haversine_km(plat, plng, dlat, dlng) * float(road_factor)
    return {
        "distance_km": round(km, 2),
        "duration_min": round(km / 30 * 60, 1),
        "geometry": [[plat, plng], [dlat, dlng]],
        "provider": "haversine",
    }


def _osrm(plat, plng, dlat, dlng):
    url = f"{settings.OSRM_URL}/route/v1/driving/{plng},{plat};{dlng},{dlat}"
    r = requests.get(url, params={"overview": "full", "geometries": "geojson"}, timeout=2.5)
    r.raise_for_status()
    route = r.json()["routes"][0]
    return {
        "distance_km": round(route["distance"] / 1000, 2),
        "duration_min": round(route["duration"] / 60, 1),
        "geometry": [[lat, lng] for lng, lat in route["geometry"]["coordinates"]],
        "provider": "osrm",
    }


def _google(plat, plng, dlat, dlng):
    r = requests.get(
        "https://maps.googleapis.com/maps/api/directions/json",
        params={"origin": f"{plat},{plng}", "destination": f"{dlat},{dlng}", "key": settings.GOOGLE_MAPS_API_KEY},
        timeout=4,
    )
    r.raise_for_status()
    leg = r.json()["routes"][0]["legs"][0]
    # Decode overview polyline
    poly = r.json()["routes"][0]["overview_polyline"]["points"]
    pts, idx, lat, lng = [], 0, 0, 0
    while idx < len(poly):
        for coord in (0, 1):
            shift = result = 0
            while True:
                b = ord(poly[idx]) - 63
                idx += 1
                result |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
            d = ~(result >> 1) if result & 1 else result >> 1
            if coord == 0:
                lat += d
            else:
                lng += d
        pts.append([lat / 1e5, lng / 1e5])
    return {
        "distance_km": round(leg["distance"]["value"] / 1000, 2),
        "duration_min": round(leg["duration"]["value"] / 60, 1),
        "geometry": pts,
        "provider": "google",
    }


def get_route(plat, plng, dlat, dlng, road_factor=1.3):
    global _FAIL_UNTIL
    provider = settings.ROUTING_PROVIDER
    if provider != "haversine" and time.time() > _FAIL_UNTIL:
        try:
            if provider == "google" and settings.GOOGLE_MAPS_API_KEY:
                return _google(plat, plng, dlat, dlng)
            if provider == "osrm":
                return _osrm(plat, plng, dlat, dlng)
        except Exception:  # network down, quota, no route ... -> fall back
            _FAIL_UNTIL = time.time() + 60
    return _fallback(plat, plng, dlat, dlng, road_factor)
