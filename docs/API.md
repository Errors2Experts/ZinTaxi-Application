# REST API v1  (`/api/v1/`)
JSON over HTTPS. Auth: `Authorization: Token <key>` (mobile apps) or the Django session (web screens; send `X-CSRFToken`).
`POST /auth/login/ {username, password}` → `{token, user{role}}` — username may be the mobile number.

| Area | Endpoint | Notes |
|---|---|---|
| Public | `GET /config/` | city boundary, tile URL, trip types, fuel URL |
| Public | `POST /fare/estimate/` | `{trip_type, pickup{lat,lng}, drop{lat,lng}}` → route geometry + itemised fare |
| Auth | `POST /auth/register/` `{name, phone, password, email?}` · `GET /auth/me/` | customer registration |
| Customer | `GET/POST /bookings/` | create → auto-assignment runs immediately |
| Customer | `GET /bookings/<id>/` · `/track/` · `POST /cancel/` | `/track/` = status, driver position, trail, ETA, status log |
| Customer | `GET /nearby-taxis/?lat&lng` | anonymous Available taxis |
| Driver | `GET /driver/me/` · `POST /driver/status/` `{status}` · `POST /driver/vehicle/` `{vehicle_id}` | |
| Driver | `POST /driver/location/` `{lat,lng,heading?,speed?}` | send every ~3 s while online |
| Driver | `GET /driver/trips/` · `POST /driver/trips/<id>/<action>/` | actions: `accept decline advance waiting_start waiting_stop` |
| Driver | `GET /driver/trips/<id>/payment-qr/` | only after completion |
| Admin | `GET /admin/live/` · `GET /admin/stats/` | fleet + queue |
| Admin | `POST /admin/bookings/<id>/assign/` `{driver_id, vehicle_id?}` · `POST /admin/bookings/<id>/status/` | |
| Shared | `GET /notifications/` · `POST /notifications/read/` | |

Errors: `{"detail": "..."}` with 400 (business rule), 401/403 (auth / role / blocked driver).
Roles are enforced server-side: a customer token cannot call `/admin/*` or `/driver/*`.

## Real-time WebSocket  (`/ws/live/`)
Same session / login as the website. `wss://host/ws/live/?since=<last notification id>[&booking=<id>]`.
Server → client frames: `{"type":"hello","unread":n,"last_id":id}`, `{"type":"notification","id","title","message","kind","booking_id","unread"}` (pushed the moment it is created),
`{"type":"track","data":{...same as /bookings/<id>/track/...}}` (every second while the watched booking changes). Client → server: `{"type":"read","ids":[...]}`, `{"type":"watch","booking":id}`.
Mobile apps can use the same socket (pass the session cookie) or keep polling `/notifications/` and `/bookings/<id>/track/`; FCM push is the usual next step for background alerts.
