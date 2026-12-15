from django.urls import path

from . import views as v

app_name = "api"
urlpatterns = [
    # public
    path("config/", v.config),
    path("fare/estimate/", v.fare_estimate),
    path("auth/login/", v.auth_login),
    path("auth/register/", v.auth_register),
    path("auth/me/", v.me),
    # customer
    path("nearby-taxis/", v.nearby_taxis),
    path("bookings/", v.bookings, name="bookings"),
    path("bookings/<int:pk>/", v.booking_detail, name="booking-detail"),
    path("bookings/<int:pk>/track/", v.booking_track, name="booking-track"),
    path("bookings/<int:pk>/waiting/", v.booking_waiting_answer, name="booking-waiting"),
    path("bookings/<int:pk>/cancel/", v.booking_cancel, name="booking-cancel"),
    # driver
    path("driver/me/", v.driver_me, name="driver-me"),
    path("driver/status/", v.driver_status, name="driver-status"),
    path("driver/vehicle/", v.driver_vehicle, name="driver-vehicle"),
    path("driver/location/", v.driver_location, name="driver-location"),
    path("driver/trips/", v.driver_trips, name="driver-trips"),
    path("driver/trips/<int:pk>/<str:action>/", v.driver_trip_action, name="driver-trip-action"),
    path("driver/trips/<int:pk>/payment-qr/", v.driver_payment_qr, name="driver-payment-qr"),
    # admin
    path("admin/live/", v.admin_live, name="admin-live"),
    path("admin/stats/", v.admin_stats, name="admin-stats"),
    path("admin/bookings/<int:pk>/assign/", v.admin_assign, name="admin-assign"),
    path("admin/bookings/<int:pk>/status/", v.admin_set_status, name="admin-status"),
    # shared
    path("notifications/", v.notifications, name="notifications"),
    path("notifications/read/", v.notifications_read, name="notifications-read"),
]
