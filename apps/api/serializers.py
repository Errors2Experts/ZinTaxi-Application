"""Plain dict builders - keeps the JSON contract explicit for the future mobile apps."""
from apps.bookings import services
from apps.bookings.models import Booking


def booking_dict(b, include_route=False, viewer=None):
    d = b.driver
    out = {
        "id": b.id,
        "code": b.code,
        "status": b.status,
        "status_label": b.get_status_display(),
        "trip_type": b.trip_type,
        "trip_type_label": b.get_trip_type_display(),
        "passengers": b.passengers,
        "notes": b.notes,
        "pickup": {"address": b.pickup_address, "lat": b.pickup_lat, "lng": b.pickup_lng},
        "drop": {"address": b.drop_address, "lat": b.drop_lat, "lng": b.drop_lng},
        "distance_km": float(b.distance_km),
        "duration_min": float(b.duration_min),
        "estimated_fare": float(b.estimated_fare),
        "final_fare": float(b.final_fare) if b.final_fare is not None else None,
        "fare": b.shown_breakdown,
        "waiting_minutes": float(b.waiting_minutes),
        "waiting_running": bool(b.waiting_started_at),
        "wait_status": b.wait_status,
        "wait_terms": services.waiting_terms(b),
        "payment_method": b.payment_method,
        "payment_status": b.payment_status,
        "platform_fee": float(b.platform_fee),
        "platform_fee_percent": float(b.platform_fee_percent),
        "driver_earning": float(b.driver_earning),
        "fee_status": b.fee_status,
        "customer": {"name": b.customer.display_name, "phone": b.customer.phone},
        "driver": d.to_public_dict() if d else None,
        "vehicle": b.vehicle.registration_number if b.vehicle else None,
        "assignment_mode": b.assignment_mode,
        "created_at": b.created_at.isoformat(),
        "completed_at": b.completed_at.isoformat() if b.completed_at else None,
        "is_active_trip": b.is_active_trip,
        "deadline": b.assignment_deadline.isoformat() if b.assignment_deadline else None,
    }
    if include_route:
        out["route"] = b.route_geometry
    return out


def track_dict(b):
    """Everything the live-tracking screen needs in one call (poll every ~3 s)."""
    d = b.driver
    pos = None
    trail = []
    if d and d.has_location:
        pos = {
            "lat": d.last_lat, "lng": d.last_lng, "heading": d.last_heading, "speed": d.last_speed_kmph,
            "at": d.last_location_at.isoformat() if d.last_location_at else None, "inside_city": d.is_inside_city,
        }
        if b.is_active_trip:
            trail = [[p.lat, p.lng] for p in b.pings.order_by("-at")[:40]][::-1]
    return {
        "booking": booking_dict(b, include_route=True),
        "driver_position": pos,
        "trail": trail,
        "eta_min": services.eta_minutes(b),
        "status_log": [{"status": s.status, "label": Booking.Status(s.status).label, "at": s.at.isoformat(), "note": s.note} for s in b.status_log.all()],
    }


def driver_dict(d):
    return {
        "id": d.id,
        "name": d.user.display_name,
        "phone": d.user.phone,
        "photo": d.user.photo_url,
        "status": d.status,
        "vehicle": d.vehicle.registration_number if d.vehicle else None,
        "vehicle_in_use": d.vehicle_in_use.registration_number if d.vehicle_in_use else None,
        "lat": d.last_lat,
        "lng": d.last_lng,
        "heading": d.last_heading,
        "speed": d.last_speed_kmph,
        "last_seen": d.last_location_at.isoformat() if d.last_location_at else None,
        "inside_city": d.is_inside_city,
        "city_label": d.city_label,
        "is_blocked": d.is_blocked,
        "approval_status": d.approval_status,
        "fuel": d.vehicle_in_use.get_fuel_type_display() if d.vehicle_in_use else None,
    }
