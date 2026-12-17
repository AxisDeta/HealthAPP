from django.db import migrations


def seed_placeholder_social_links(apps, schema_editor):
    SocialLink = apps.get_model("dashboard", "SocialLink")
    if SocialLink.objects.exists():
        return
    defaults = [
        ("facebook", "https://facebook.com/chiahomecare", 1),
        ("instagram", "https://instagram.com/chiahomecare", 2),
        ("x", "https://x.com/chiahomecare", 3),
        ("tiktok", "https://tiktok.com/@chiahomecare", 4),
    ]
    for platform, url, order in defaults:
        SocialLink.objects.create(
            platform=platform,
            url=url,
            is_active=True,
            display_order=order,
        )


def reverse_seed(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("dashboard", "0005_caregiveraccess"),
    ]

    operations = [
        migrations.RunPython(seed_placeholder_social_links, reverse_seed),
    ]
