import uuid

from django.contrib.auth.models import User
from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver


class UserProfile(models.Model):
    """Extends Django's built-in User with a mall parking role."""

    class Role(models.TextChoices):
        ADMIN = 'ADMIN', 'Mall Management'
        SECURITY = 'SECURITY', 'Security Staff'

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name='profile',
    )
    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.SECURITY,
    )
    phone_number = models.CharField(
        max_length=20,
        blank=True,
        default='',
    )

    def __str__(self) -> str:
        return f'{self.user.username} ({self.get_role_display()})'


@receiver(post_save, sender=User)
def create_user_profile(sender, instance, created, **kwargs):
    """Auto-create a UserProfile whenever a new User is created."""
    if created:
        default_role = (
            UserProfile.Role.ADMIN
            if instance.is_superuser
            else UserProfile.Role.SECURITY
        )
        UserProfile.objects.create(user=instance, role=default_role)


class Shop(models.Model):
    """Represents a tenant shop registered for mall parking privileges."""

    shop_name = models.CharField(max_length=150)
    floor = models.CharField(max_length=50)
    owner_name = models.CharField(max_length=150)
    phone_number = models.CharField(max_length=20)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['shop_name']

    def __str__(self) -> str:
        return f'{self.shop_name} ({self.floor} Floor)'


class Vehicle(models.Model):
    """Represents a vehicle associated with a mall shop and its QR pass."""

    class VehicleType(models.TextChoices):
        CAR = 'CAR', 'Car'
        BIKE = 'BIKE', 'Bike'
        SUV = 'SUV', 'SUV'

    shop = models.ForeignKey(
        Shop,
        on_delete=models.CASCADE,
        related_name='vehicles',
    )
    vehicle_number = models.CharField(max_length=20, unique=True)
    vehicle_type = models.CharField(
        max_length=10,
        choices=VehicleType.choices,
    )
    qr_token = models.UUIDField(
        default=uuid.uuid4,
        unique=True,
        editable=False,
    )
    qr_code = models.ImageField(
        upload_to='qr_codes/',
        blank=True,
        null=True,
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self) -> str:
        return f'{self.vehicle_number} ({self.get_vehicle_type_display()})'


@receiver(post_save, sender=Vehicle)
def create_vehicle_qr_sticker(sender, instance, created, **kwargs):
    """Automatically generate a QR sticker when a new Vehicle is saved without one."""
    if created and not getattr(instance, '_skip_qr_signal', False) and not instance.qr_code:
        from .utils import generate_vehicle_qr_sticker

        generate_vehicle_qr_sticker(instance)


class ScanLog(models.Model):
    """Audit trail entry recorded whenever Security or Admin verifies a vehicle QR pass."""

    vehicle = models.ForeignKey(
        Vehicle,
        on_delete=models.CASCADE,
        related_name='scan_logs',
    )
    scanned_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        related_name='scan_logs',
    )
    scanned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-scanned_at']

    def __str__(self) -> str:
        scanner = self.scanned_by.username if self.scanned_by else 'Unknown'
        return f'{self.vehicle.vehicle_number} scanned by {scanner}'
