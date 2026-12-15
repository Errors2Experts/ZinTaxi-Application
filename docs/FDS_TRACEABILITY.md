# FDS V1.1 → implementation map

## Customer (5.1)
| Ref | Implemented in |
|---|---|
| FR-C-01/02 register, login, profile | `apps/accounts` (login by mobile / username / e-mail), `portal/profile` |
| FR-C-03 pickup & drop on map | `static/js/book.js` (tap map, address search via OSM Nominatim, "use my location") |
| FR-C-04/05 trip type, passengers, notes | `customer/book.html`, `Booking` |
| FR-C-06 distance + city-aware fare estimate | `pricing/engine.py`, `POST /api/v1/fare/estimate/` |
| FR-C-07 booking ID + confirmation + admin notified | `bookings/services.create_booking` (ID `ZT00001`) |
| FR-C-08 history | Customer › My bookings |
| FR-C-09 attender details | `DriverProfile.to_public_dict`, track screen driver card |
| FR-C-10/11 status + live location | `static/js/track.js`, `GET /api/v1/bookings/<id>/track/` |
| FR-C-12 notifications | `bookings/notify.py`, bell + toasts + browser notification |

## Driver (5.2)
FR-D-01 login/dashboard/blocked refused (`accounts/decorators`, `api/permissions.IsDriver`) · FR-D-02 status ·
FR-D-03 own bookings only (`services._own`) · FR-D-04 ordered trip steps + decline (`services.advance_status`) ·
FR-D-05 upload + OCR (`fleet/ocr.py`, Admin verifies) · FR-D-06 expiry reminders (`process_blocks` command) ·
FR-D-07 notifications · FR-D-08 GPS sharing + city status · FR-D-09 access restrictions ·
FR-D-10 UPI QR after completion (`fleet/upi.py`, `qr_modal.js`) · FR-D-11 fuel price link (`/fuel-prices/`).

## Admin (5.3) — `portal/views_admin.py`
FR-A-01 dashboard · A-02 customers · A-03 drivers/vehicles (max 2) · A-04 availability · A-05 auto + manual assignment ·
A-06 booking/trip management · A-07 live map + Inside/Outside City · A-08 document verification ·
A-09 expiry list · A-10 configuration · A-11 history/filters · A-12/13 reports · A-15 unblock · A-16 fuel link.
**FR-A-14 attendance: screen + Admin-only access are in place; workflow is open item OI-02 and, per the FDS, is added by change request.**

## Fare engine (5.4) — `pricing/engine.py` (all values from DB, nothing hard-coded)
F-01 base · F-02 city-aware per-km (route sampled against the city boundary) · F-03 minimum fare/distance · F-04 per trip type ·
F-05 return charge · F-06 allowance · F-07 waiting (driver start/stop timer), night, extra stops · F-08 toll/parking/permit (Admin) ·
F-09 discount · F-10 GST + convenience fee · F-11 itemised breakdown everywhere.

## Vehicle / assignment (5.7)
V-01/02 vehicles, max two drivers (`DriverProfile.clean`, `DriverForm`) · V-03 attender capture · V-04 city boundary (centre+radius or polygon) ·
V-05 nearest-driver auto-assign with Admin queue fallback (`bookings/services.auto_assign`) · V-06/07 wrong-vehicle countdown and 10-day auto-block
(`fleet/services.py`) · V-08 Inside/Outside City.

---
## Decisions & deviations — please confirm with the client
1. **GPS while Available.** FR-D-08 says location is shared "during active trips only", but nearest-driver assignment (FR-V-05) needs a recent position *before* a trip.
   Default: share while Available/Busy (not Offline). Switch off in Configuration › *Track available drivers* (then auto-assign has no data and everything goes to the Admin queue).
2. **Wrong-vehicle detection (OI-07).** Driver picks "Vehicle in use today" (default: associated vehicle); Admin may assign a specific vehicle. If the trip completes on a non-associated vehicle the 10-day timer starts; one open countdown per driver. Block days are configurable.
3. **Decline / no response → Admin queue** (no automatic second attempt), exactly as FR-V-05. Response time-out is configurable (default 120 s).
4. **Customer cancel (OI-05)** is off by default (FDS: Admin cancels). Toggle in Configuration.
5. **Live updates use 3-second polling**, not WebSockets — simple to host on a small VPS. The `/track/` and `/admin/live/` endpoints can be fronted by Django Channels later without changing the screens' logic.
6. **Notifications** are in-app + browser/PWA notifications while the app is open. Background push (FCM/Web-Push) and SMS/OTP/WhatsApp are optional channels the client pays for; `bookings/notify.py` is the single hook.
7. **UPI** is a static QR (uploaded image, or generated from UPI ID) — no payment gateway, as per FDS 2.4.
8. **Maps.** Default is OpenStreetMap tiles/OSRM/Nominatim (free, fair-use). FDS names the client's Google Maps account: set `ROUTING_PROVIDER=google` + `GOOGLE_MAPS_API_KEY` for routing; swap the tile layer in `taxi.js`/settings for Google tiles if licensed.
9. **OCR** needs the Tesseract binary on the server; without it uploads still work and the Admin types the values.
10. **Android package** is produced from the PWA (Trusted Web Activity / Bubblewrap) at phase 9 — not part of this repo; see `FUTURE_MOBILE_APPS.md`.
11. **Fuel page URL** default is `https://www.ndtv.com/fuel-prices`; set the exact Tamil Nadu page in Configuration.
12. Seed city is Dindigul centre + 8 km radius with demo place names; replace with the client's boundary (OI-06).
