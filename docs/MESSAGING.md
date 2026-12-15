# WhatsApp + e-mail delivery

Every notification the system creates (booking received, driver assigned/confirmed, on the way, arrived, started, completed,
cancelled, new trip request for the driver, queue alerts for Admin, licence-expiry reminders, ID blocked...) is
1. pushed **instantly** to any open screen over the WebSocket (toast + chime + bell + phone/desktop notification, no refresh), and
2. sent to the user's **WhatsApp number** and **e-mail address** in the background.

Delivery never delays or breaks a booking. Every attempt is listed in **Admin > WhatsApp & E-mail** (sent / failed / logged-only), with a *Send test message* form.
Switch channels on/off in **Admin > Configuration > Dispatch & site**.
The user's number comes from their profile phone (10-digit Indian numbers get +91 automatically; change `DEFAULT_COUNTRY_CODE`).

## Switch on e-mail (e.g. Gmail)
Create an *App Password* for the sending account, then set in the server environment (`.env`):
```
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=smtp.gmail.com
EMAIL_HOST_USER=youraccount@gmail.com
EMAIL_HOST_PASSWORD=<app password>
DEFAULT_FROM_EMAIL=Zip Taxi <youraccount@gmail.com>
SITE_URL=https://yourdomain.com
```

## Switch on WhatsApp - option A: Meta WhatsApp Business Cloud API (official)
1. Create a Meta Business account + WhatsApp Business app (developers.facebook.com), add and verify the business phone number.
2. Create a **permanent access token** and note the **Phone number ID**.
3. WhatsApp only lets a business message a customer first through an **approved template**. Create a *Utility* template whose body has one variable, e.g.
   `Zip Taxi update: {{1}}` and get it approved (usually minutes to a day).
```
WHATSAPP_PROVIDER=meta
META_WA_TOKEN=<permanent token>
META_WA_PHONE_NUMBER_ID=<phone number id>
META_WA_TEMPLATE=<template name>
META_WA_TEMPLATE_LANG=en
```
Without `META_WA_TEMPLATE` plain text is sent, which WhatsApp delivers only inside the 24-hour window after the user last messaged your number.

## Option B: Twilio WhatsApp
```
WHATSAPP_PROVIDER=twilio
TWILIO_ACCOUNT_SID=...
TWILIO_AUTH_TOKEN=...
TWILIO_WHATSAPP_FROM=whatsapp:+14155238886   # sandbox number, or your approved sender
```
(In the Twilio sandbox each phone must first send the join code to the sandbox number.)

## Notes
- Costs: WhatsApp business-initiated conversations and SMS/e-mail volume are billed by the provider - the client's own account (see FDS section on optional services).
- Keep sensitive details out of messages; they contain only trip status, driver name, vehicle number and fare.
- Tell users in the Terms that trip updates are sent on WhatsApp/e-mail (consent).
- To add SMS/OTP later, add one more channel function in `apps/bookings/messaging.py`.
