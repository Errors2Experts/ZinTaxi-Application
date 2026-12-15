"""Fare engine (FDS 5.4, FR-F-01 ... FR-F-11).

`calculate_fare` is a pure function of the Admin-configured FareRule, so it can be
unit tested and reused unchanged by the future mobile apps through the API.
"""
from decimal import ROUND_HALF_UP, Decimal

from .geo import sample_polyline
from .models import CityBoundary, FareRule, SiteSettings
from .routing import get_route

TWO = Decimal("0.01")


def _d(v):
    return v if isinstance(v, Decimal) else Decimal(str(v or 0))


def _q(v):
    return _d(v).quantize(TWO, rounding=ROUND_HALF_UP)


def inside_fraction(geometry, city=None):
    """Share (0-1) of a route that lies inside the city limits (FR-F-02)."""
    city = city or CityBoundary.load()
    pts = list(sample_polyline([tuple(p) for p in geometry], step_km=0.2))
    if not pts:
        return 1.0
    inside = sum(1 for lat, lng in pts if city.contains(lat, lng))
    return inside / len(pts)


def is_night(hour, rule):
    s, e = rule.night_start_hour, rule.night_end_hour
    return (hour >= s or hour < e) if s > e else (s <= hour < e)


def calculate_fare(
    trip_type,
    distance_km,
    inside_frac=1.0,
    waiting_minutes=0,
    toll=0,
    parking=0,
    permit=0,
    extra_stops=0,
    pickup_hour=None,
    rule=None,
):
    """Return an itemised fare dict: {items: [...], subtotal, discount, convenience_fee, gst, total}."""
    rule = rule or FareRule.for_type(trip_type)
    distance = _d(distance_km)
    items = []

    def add(code, label, amount, detail=""):
        amount = _q(amount)
        if amount != 0:
            items.append({"code": code, "label": label, "amount": float(amount), "detail": detail})
        return amount

    # distance basis
    travel_km = distance * 2 if rule.charge_return_distance else distance
    chargeable = max(travel_km, _d(rule.min_distance_km))
    frac = Decimal(str(min(max(inside_frac, 0), 1)))
    km_in = chargeable * frac
    km_out = chargeable - km_in

    total = Decimal(0)
    total += add("base", "Base fare", rule.base_fare)
    d_in = add(
        "dist_in", "Distance inside city", km_in * _d(rule.per_km_inside),
        f"{km_in.quantize(TWO)} km x Rs {rule.per_km_inside}/km",
    )
    d_out = add(
        "dist_out", "Distance outside city", km_out * _d(rule.per_km_outside),
        f"{km_out.quantize(TWO)} km x Rs {rule.per_km_outside}/km",
    )
    total += d_in + d_out

    # FR-F-03 minimum fare - the higher result applies
    if total < _d(rule.min_fare):
        total += add("min_adj", "Minimum fare adjustment", _d(rule.min_fare) - total)

    total += add("return", "Return / one-way charge", rule.return_charge)
    total += add("allowance", "Driver allowance", rule.driver_allowance)
    if pickup_hour is not None and _d(rule.night_charge) and is_night(pickup_hour, rule):
        total += add("night", "Night charge", rule.night_charge)
    total += add("stops", "Extra stops", _d(rule.extra_stop_charge) * int(extra_stops or 0), f"{extra_stops} stop(s)")

    billable_wait = max(Decimal(0), _d(waiting_minutes) - rule.free_waiting_minutes)
    total += add(
        "waiting", "Waiting charge", billable_wait / 60 * _d(rule.waiting_rate_per_hour),
        f"{_d(waiting_minutes).quantize(Decimal('0.1'))} min x Rs {rule.waiting_rate_per_hour}/hr",
    )
    total += add("toll", "Toll", toll)
    total += add("parking", "Parking", parking)
    total += add("permit", "Permit", permit)

    subtotal = _q(total)
    discount = _q(subtotal * _d(rule.discount_percent) / 100)
    convenience = _q(rule.convenience_fee)
    taxable = subtotal - discount + convenience
    gst = _q(taxable * _d(rule.gst_percent) / 100)
    grand = _q(taxable + gst)

    if discount:
        items.append({"code": "discount", "label": f"Discount ({rule.discount_percent}%)", "amount": -float(discount), "detail": ""})
    if convenience:
        items.append({"code": "convenience", "label": "Convenience fee", "amount": float(convenience), "detail": ""})
    if gst:
        items.append({"code": "gst", "label": f"GST ({rule.gst_percent}%)", "amount": float(gst), "detail": ""})

    return {
        "trip_type": trip_type,
        "distance_km": float(distance),
        "chargeable_km": float(chargeable),
        "inside_fraction": round(float(frac), 3),
        "items": items,
        "subtotal": float(subtotal),
        "discount": float(discount),
        "convenience_fee": float(convenience),
        "gst": float(gst),
        "total": float(grand),
    }


def estimate_for_points(trip_type, plat, plng, dlat, dlng, pickup_hour=None, **extras):
    """Route + city-aware fare for a Customer's pickup/drop (FR-C-06)."""
    site = SiteSettings.load()
    route = get_route(plat, plng, dlat, dlng, road_factor=site.road_factor)
    frac = inside_fraction(route["geometry"])
    fare = calculate_fare(trip_type, route["distance_km"], frac, pickup_hour=pickup_hour, **extras)
    return route, fare
