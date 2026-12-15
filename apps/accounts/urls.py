from django.urls import path

from . import views

app_name = "accounts"
urlpatterns = [
    path("login/", views.login_view, name="login"),
    path("admin-verify/", views.admin_verify, name="admin_verify"),
    path("admin-resend/", views.admin_resend, name="admin_resend"),
    path("forgot/", views.forgot_view, name="forgot"),
    path("driver/", views.driver_login, name="driver_login"),
    path("driver/verify/", views.driver_verify, name="driver_verify"),
    path("driver/resend/", views.driver_resend, name="driver_resend"),
    path("driver/change-number/", views.driver_edit_number, name="driver_change"),
    path("register/", views.register_view, name="register"),
    path("logout/", views.logout_view, name="logout"),
]
