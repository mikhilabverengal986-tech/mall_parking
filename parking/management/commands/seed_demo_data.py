from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import BaseCommand

from parking.models import Shop, UserProfile, Vehicle
from parking.utils import generate_vehicle_qr_sticker


class Command(BaseCommand):
    help = 'Populate demo admin, security guard, sample shops, vehicles, and QR stickers.'

    def handle(self, *args, **options):
        call_command('ensure_default_admin')

        guard, guard_created = User.objects.get_or_create(
            username='guard1',
            defaults={
                'first_name': 'Ramesh',
                'last_name': 'Kumar',
                'is_active': True,
            },
        )
        if guard_created:
            guard.set_password('guard123')
            guard.save()
            self.stdout.write(self.style.SUCCESS('Created demo security guard "guard1".'))
        else:
            self.stdout.write(self.style.NOTICE('Demo security guard "guard1" already exists.'))

        profile, _ = UserProfile.objects.update_or_create(
            user=guard,
            defaults={'role': UserProfile.Role.SECURITY},
        )
        if not profile.phone_number:
            profile.phone_number = '+91 9876500001'
            profile.save(update_fields=['phone_number'])

        demo_shops = [
            {
                'shop_name': 'Space Tech Electronics',
                'floor': 'Ground',
                'owner_name': 'Vikram Mehta',
                'phone_number': '+91 9876543210',
                'vehicles': [
                    ('MH12AB1001', Vehicle.VehicleType.CAR),
                ],
            },
            {
                'shop_name': 'Brew & Bite Cafe',
                'floor': 'First',
                'owner_name': 'Ananya Iyer',
                'phone_number': '+91 9811122334',
                'vehicles': [
                    ('MH12XY2002', Vehicle.VehicleType.SUV),
                    ('MH12CD2003', Vehicle.VehicleType.BIKE),
                ],
            },
        ]

        for shop_data in demo_shops:
            shop, shop_created = Shop.objects.get_or_create(
                shop_name=shop_data['shop_name'],
                floor=shop_data['floor'],
                defaults={
                    'owner_name': shop_data['owner_name'],
                    'phone_number': shop_data['phone_number'],
                },
            )
            action = 'Created' if shop_created else 'Found'
            self.stdout.write(f'{action} shop: {shop}')

            for plate, v_type in shop_data['vehicles']:
                vehicle, v_created = Vehicle.objects.get_or_create(
                    vehicle_number=plate,
                    defaults={
                        'shop': shop,
                        'vehicle_type': v_type,
                        'is_active': True,
                    },
                )
                if not vehicle.qr_code:
                    generate_vehicle_qr_sticker(vehicle)
                v_action = 'Created' if v_created else 'Verified'
                self.stdout.write(f'  {v_action} vehicle {vehicle.vehicle_number} (QR: {vehicle.qr_code.name})')
