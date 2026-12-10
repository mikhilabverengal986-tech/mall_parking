from django.contrib.auth.models import User
from django.core.management.base import BaseCommand

from parking.models import UserProfile


class Command(BaseCommand):
    help = 'Ensure a default superuser (admin / admin123) exists for Mall Management.'

    def handle(self, *args, **options):
        user, created = User.objects.get_or_create(
            username='admin',
            defaults={
                'email': 'admin@mallparking.local',
                'is_staff': True,
                'is_superuser': True,
            },
        )
        if created:
            user.set_password('admin123')
            user.save()
            self.stdout.write(
                self.style.SUCCESS('Created default superuser "admin" (password: admin123).')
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
                    'Default superuser "admin" already exists'
                    + (' (permissions ensured).' if updated else '.')
                )
            )

        UserProfile.objects.update_or_create(
            user=user,
            defaults={'role': UserProfile.Role.ADMIN},
        )
