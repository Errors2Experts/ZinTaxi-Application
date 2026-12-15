from django.contrib import admin

from .models import DriverDocument, DriverProfile, Vehicle, WrongVehicleEvent

admin.site.register(Vehicle)
admin.site.register(DriverProfile)
admin.site.register(DriverDocument)
admin.site.register(WrongVehicleEvent)
