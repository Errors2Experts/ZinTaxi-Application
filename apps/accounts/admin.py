from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User


@admin.register(User)
class ZipUserAdmin(UserAdmin):
    list_display = ("username", "first_name", "phone", "role", "is_active")
    list_filter = ("role", "is_active")
    search_fields = ("username", "first_name", "phone", "email")
    fieldsets = UserAdmin.fieldsets + (("Zip Taxi", {"fields": ("role", "phone", "photo")}),)
    add_fieldsets = UserAdmin.add_fieldsets + (("Zip Taxi", {"fields": ("role", "phone")}),)
