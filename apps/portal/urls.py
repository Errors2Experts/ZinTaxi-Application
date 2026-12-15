from django.urls import path

from . import views_admin as a
from . import views_customer as c
from . import views_driver as d
from . import views_public as p

app_name = "portal"
urlpatterns = [
    path("", p.landing, name="landing"),
    path("demo/", p.demo, name="demo"),
    path("drive-with-us/", p.driver_apply, name="driver_apply"),
    path("drive-with-us/thanks/", p.driver_apply_done, name="driver_apply_done"),
    path("home/", p.home, name="home"),
    path("fuel-prices/", p.fuel, name="fuel"),
    path("profile/", p.profile, name="profile"),
    path("notifications/", p.notifications, name="notifications"),
    path("manifest.webmanifest", p.manifest, name="manifest"),
    path("sw.js", p.service_worker, name="sw"),
    path("offline/", p.offline, name="offline"),
    # customer
    path("customer/", c.home, name="customer_home"),
    path("customer/book/", c.book, name="customer_book"),
    path("customer/bookings/", c.bookings, name="customer_bookings"),
    path("customer/bookings/<int:pk>/", c.booking_detail, name="customer_booking"),
    # driver
    path("driver/", d.home, name="driver_home"),
    path("driver/trips/", d.trips, name="driver_trips"),
    path("driver/trips/<int:pk>/", d.trip, name="driver_trip"),
    path("driver/documents/", d.documents, name="driver_documents"),
    path("driver/earnings/", d.earnings, name="driver_earnings"),
    # admin
    path("manage/", a.home, name="admin_home"),
    path("manage/trips/", a.trips, name="admin_trips"),
    path("manage/more/", a.more, name="admin_more"),
    path("manage/live/", a.live, name="admin_live"),
    path("manage/bookings/", a.bookings, name="admin_bookings"),
    path("manage/bookings/new/", a.booking_new, name="admin_booking_new"),
    path("manage/bookings/<int:pk>/", a.booking_detail, name="admin_booking"),
    path("manage/assignment-log/", a.assignment_log, name="admin_assignment_log"),
    path("manage/customers/", a.customers, name="admin_customers"),
    path("manage/drivers/", a.drivers, name="admin_drivers"),
    path("manage/drivers/new/", a.driver_form, name="admin_driver_form"),
    path("manage/drivers/<int:pk>/edit/", a.driver_form, name="admin_driver_form"),
    path("manage/vehicles/", a.vehicles, name="admin_vehicles"),
    path("manage/vehicles/new/", a.vehicle_form, name="admin_vehicle_form"),
    path("manage/vehicles/<int:pk>/edit/", a.vehicle_form, name="admin_vehicle_form"),
    path("manage/documents/", a.documents, name="admin_documents"),
    path("manage/documents/<int:pk>/", a.document_review, name="admin_document_review"),
    path("manage/applications/", a.applications, name="admin_applications"),
    path("manage/applications/<int:pk>/action/", a.application_action, name="admin_application_action"),
    path("manage/fees/", a.fees, name="admin_fees"),
    path("manage/blocked/", a.blocked, name="admin_blocked"),
    path("manage/attendance/", a.attendance, name="admin_attendance"),
    path("manage/messages/", a.message_log, name="admin_messages"),
    path("manage/config/", a.config, name="admin_config"),
    path("manage/reports/", a.reports, name="admin_reports"),
]
