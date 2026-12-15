from django.db import migrations


def set_radius(apps, schema_editor):
    apps.get_model("pricing", "SiteSettings").objects.update(search_radius_km=6)


class Migration(migrations.Migration):
    dependencies = [("pricing", "0003_sitesettings_auto_assign_enabled_and_more")]
    operations = [migrations.RunPython(set_radius, migrations.RunPython.noop)]
