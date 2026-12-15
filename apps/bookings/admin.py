from django.contrib import admin

from .models import AssignmentLog, Booking, LocationPing, MessageLog, Notification, TripStatusLog

admin.site.register(Booking)
admin.site.register(TripStatusLog)
admin.site.register(AssignmentLog)
admin.site.register(LocationPing)
admin.site.register(Notification)
admin.site.register(MessageLog)
