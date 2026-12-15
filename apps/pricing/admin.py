from django.contrib import admin

from .models import CityBoundary, FareRule, SiteSettings

admin.site.register(CityBoundary)
admin.site.register(SiteSettings)
admin.site.register(FareRule)
