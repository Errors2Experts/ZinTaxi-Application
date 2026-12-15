# Zip Taxi — Taxi Booking Website, Management System & PWA (Django)

Complete working implementation of **FDS V1.1** (Errors2Experts IT Training & IT Services for Zip Taxi).
One Django project serves the **Customer, Driver and Admin** portals as a responsive website and installable
**PWA**, on top of a **REST API (v1)** that the future native **Customer / Driver / Admin apps** will reuse.

## Quick start (2 minutes)

```bash
./run_demo.sh          # Windows: run_demo.bat
```
Then open **http://127.0.0.1:8000**. This installs dependencies, creates the database, loads demo data, starts the
server **and** a driver simulator so the live-tracking animations run by themselves.

Manual steps: `pip install -r requirements.txt && python manage.py migrate && python manage.py seed_demo && python manage.py runserver`
and, in a second terminal, `python manage.py simulate_drivers --autopilot`.

| Role | Login | Password |
|---|---|---|
| Admin | `admin` | `admin123` |
| Customer | `9000000001` | `demo123` |
| Drivers | `9000000101` … `9000000106` | `demo123` |

Change these before going live. **Public animated demo (no login): `/demo/`.**

## New in this version
- **Real-time, no refresh:** WebSocket push (`/ws/live/`). Notifications pop up the moment they happen; reloading never repeats old ones; live taxi frames every second.
- **WhatsApp + e-mail:** every notification is also sent to the user's WhatsApp and e-mail (Meta Cloud API or Twilio; SMTP). See `docs/MESSAGING.md`. Admin > *WhatsApp & E-mail* shows the log and a test-send form.
- **Rapido-style car booking:** full-screen map + floating bottom sheet, animated ride cards with live prices (Local / One-way / Round trip, cars only), one-tap booking.
- **More animation:** headlight beams, motion trails, comet racing along the route, arrival bursts, car riding the progress bar, parallax city + light particles on the landing page.

## The animations (what to show the client)

| Where | What you see |
|---|---|
| `/` landing | Animated night-city scene: taxi driving with spinning wheels, parallax skyline, traffic, route arc with a car travelling pickup → drop |
| `/demo/` | A complete simulated ride: booking → fare count-up → radar "finding driver" → nearest taxi selected → drives to pickup → trip → completion with confetti. 1×/2×/4× speed |
| Customer › Book | Tap map / search address, route draws itself, fare rows animate, nearby taxis glide around |
| Customer › Trip | Radar while finding a driver, then taxi glides & rotates on a flowing route, ETA, progress bar, animated stepper, confetti on completion |
| Admin › Live map | Every taxi gliding in real time (colour = Available / Busy / Offline), pulsing city boundary, Inside/Outside City badges, active trip lines |
| Driver › Dashboard | Own taxi on the map, pulsing "new trip request" card with countdown + chime, **Demo GPS** mode (taxi drives itself) |

Live demo with two windows: log in as the customer, book a ride; open the Admin live map beside it; run
`python manage.py simulate_drivers --autopilot`. Driver accepts, drives to the pickup and completes automatically.

## Tech stack
Python 3.10+ · Django 5.x · Channels/Daphne (WebSocket) · Django REST Framework (token + session auth) · SQLite (PostgreSQL via `DATABASE_URL`)
· Leaflet + OpenStreetMap (vendored, no API key; Google Maps/Directions switchable) · WhiteNoise · PWA (manifest + service worker).

## Project layout
```
config/            settings, urls
apps/accounts      users + roles (customer/driver/admin), login by mobile number
apps/pricing       city boundary, fare rules, site settings, fare engine, routing
apps/fleet         vehicles, drivers, documents + OCR, ID blocking, UPI QR
apps/bookings      bookings, trip workflow, auto-assignment, notifications, simulator
apps/api           REST API v1 (used by web screens now, mobile apps later)
apps/portal        Customer / Driver / Admin web screens
static/js/taxi.js  the animation toolkit (gliding rotating taxis, animated routes, radar, pins)
docs/              architecture, API, FDS traceability, mobile-app roadmap, deployment
```

## Tests
`python manage.py test apps` — 22 tests (incl. WhatsApp/e-mail delivery and the WebSocket push) covering fare rules, nearest-driver assignment, decline → Admin queue,
timeouts, workflow order, 10-day wrong-vehicle block + unblock, geofence status, role enforcement.

## Read next
`docs/FDS_TRACEABILITY.md` (every FR → where it lives, plus the **decisions/deviations to confirm with the client**),
`docs/FUTURE_MOBILE_APPS.md`, `docs/API.md`, `docs/DEPLOYMENT.md`, `docs/MESSAGING.md`.

> Seeded fare values (₹23/km inside city, ₹13/km outside, ₹100/hr waiting, 5 % GST) are the **illustrations from the
> FDS**, not final prices. Replace them in Admin › Configuration once the client closes OI-01 / OI-06.

## v3 — Figma design skin
The UI now follows the "Zip Taxi Web mobile application" Figma prototype (Admin + Driver panels, 412px mobile layout, Sora/Inter fonts) with added motion.
- Driver login uses a mobile number + 6-digit OTP sent over WhatsApp/email (demo OTP shown on screen when `DEBUG` and the console provider are on).
- `static/img/hero-car.jpg` is a low-resolution crop from the Figma screenshot — replace it with the original Figma export.
- Screens not retrieved from Figma (Notifications, OCR extraction, Driver profile, Customers, Booking History, Driver Utilisation) use the same style by inference. The customer portal keeps the Rapido-style booking sheet (no customer screens in the Figma).

## v4 — Responsive web app
One codebase, three layouts: phone (Figma mobile design, bottom nav), tablet (full-width multi-column cards) and desktop >=1024px (left sidebar, 3-4 column dashboards, split-screen login). Rules: static/css/responsive.css.

## v5 additions
- **Dispatch**: Admin → Config → Dispatch. Auto-assign nearest *approved* available driver within **6 km** (configurable), or switch auto-assign off and assign manually from the booking page (nearby drivers are flagged).
- **Fuel type** (Petrol / Diesel / CNG / Electric / Hybrid) on every vehicle and on the driver application.
- **Drive with us** (`/drive-with-us/`): public application with personal, licence, vehicle and document details. Admin reviews at *Manage → Driver applications*; only approved drivers can go online and receive rides.
- **Waiting charges (Rapido style)**: driver taps *Ask waiting charge* at the pickup; the customer gets a Yes/No pop-up with the rate; the ride can start only after the customer answers.
- **Payment & platform fee**: after the trip the driver chooses **Cash (COD)** or **UPI**. Platform fee % (Config) is calculated per trip; Admin settles at *Manage → Platform fees*. Drivers see earnings at *Earnings*.
- **Single admin**: only one admin session is live. A second admin login needs an OTP sent to that admin account's WhatsApp/e-mail and signs the first session out (idle timeout `ADMIN_SESSION_IDLE_MINUTES`, default 15). In DEBUG/console mode the OTP is shown on screen.
- New home page (slider, about us, services, fleet, testimonials) and Figma-style customer home with animations.
