from django.contrib.auth.models import User
from django.core.management.base import BaseCommand

from parking.models import SecurityPinConfig, UserProfile


class Command(BaseCommand):
    help = 'Ensure default superuser (spacemall / spacemall123) and Gate PIN config exist.'

    def handle(self, *args, **options):
        user, created = User.objects.get_or_create(
            username='spacemall',
            defaults={
                'email': 'spacemall@mallparking.local',
                'is_staff': True,
                'is_superuser': True,
            },
        )
        if created:
            user.set_password('spacemall123')
            user.save()
            self.stdout.write(
                self.style.SUCCESS(
                    'Created default superuser "spacemall" (password: spacemall123).'
                )
            )
        else:
            updated = False
            if not user.is_superuser or not user.is_staff:
                user.is_superuser = True
                user.is_staff = True
                user.save(update_fields=['is_superuser', 'is_staff'])
                updated = True
            self.stdout.write(
                self.style.NOTICE(
                    'Default superuser "spacemall" already exists'
                    + (' (permissions ensured).' if updated else '.')
                )
            )

        UserProfile.objects.update_or_create(
            user=user,
            defaults={'role': UserProfile.Role.ADMIN},
        )
        SecurityPinConfig.get_active_config()
