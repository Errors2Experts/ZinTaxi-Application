# Roadmap: from one PWA to three apps (Customer · Driver · Admin)

The project is already split the way the three apps will be:

| Today (web/PWA) | Future app | Talks to |
|---|---|---|
| `portal/views_customer.py` + `book.js`, `track.js` | **Customer app** | `/bookings/`, `/fare/estimate/`, `/bookings/<id>/track/`, `/nearby-taxis/`, `/notifications/` |
| `portal/views_driver.py` + `driver.js` | **Driver app** | `/driver/*` (status, location, trips, payment-qr) |
| `portal/views_admin.py` + `admin_live.js` | **Admin app** | `/admin/*`, `/bookings/`, reports (add endpoints as needed) |

All business rules (fares, dispatch, workflow, blocking) live in `apps/*/services.py` and `pricing/engine.py`, **not** in views or JavaScript,
so a native app only needs screens + this API. Nothing has to be rewritten server-side.

**Suggested path**
1. *Now (FDS phases 8–9):* ship the PWA; wrap it as an Android package with Bubblewrap/TWA for Google Play.
2. *Next:* build native apps (Flutter or React Native: one codebase, Android + iOS). Use token login, reuse the JSON contract above.
   Driver app: background location service posting to `/driver/location/` and FCM for new-trip alerts.
3. *Real-time upgrade:* add Django Channels + Redis and publish `track`/`live` payloads over WebSocket; keep polling as fallback.
4. *Split deployment (optional):* the three apps can share this one backend; Admin can stay web-only.

The animation code is a thin layer over Leaflet; in native apps the same behaviour (glide between fixes over ~3 s,
rotate to bearing, trim the route behind the car) maps to `AnimatedMarker` in Google Maps / Mapbox SDKs. Reference implementation: `static/js/taxi.js`.
