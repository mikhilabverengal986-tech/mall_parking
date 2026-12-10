import hashlib
import uuid

from django.conf import settings
from django.contrib.auth.models import User
from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils.crypto import constant_time_compare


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
    secondary_phone = models.CharField(max_length=20, blank=True, null=True)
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
        blank=True,
        related_name='scan_logs',
    )
    scanned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-scanned_at']

    def __str__(self) -> str:
        scanner = self.scanned_by.username if self.scanned_by else 'Gate PIN Device'
        return f'{self.vehicle.vehicle_number} scanned by {scanner}'


class SecurityPinConfig(models.Model):
    """Stores the configurable Security Gate PIN used for QR scan verification."""

    pin = models.CharField(max_length=20, default='1234')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Security Gate PIN Config'
        verbose_name_plural = 'Security Gate PIN Config'

    def __str__(self) -> str:
        return f'Gate PIN (updated {self.updated_at:%Y-%m-%d %H:%M})'

    @classmethod
    def get_active_config(cls) -> 'SecurityPinConfig':
        config, _ = cls.objects.get_or_create(pk=1, defaults={'pin': '1234'})
        return config

    def get_pin_version(self) -> str:
        """Return a short non-reversible hash of the active PIN for client storage keying."""
        raw = f'{settings.SECRET_KEY}:gate-pin-version:{self.pk}:{self.pin}'.encode('utf-8')
        return hashlib.sha256(raw).hexdigest()[:16]

    def make_cookie_token(self) -> str:
        """Return a pure-hex signed token bound to the active PIN (safe for Safari cookies)."""
        raw = f'{settings.SECRET_KEY}:gate-pin-cookie:{self.pk}:{self.pin}'.encode('utf-8')
        return hashlib.sha256(raw).hexdigest()

    def is_valid_cookie(self, token: str | None) -> bool:
        if not token:
            return False
        return constant_time_compare(token.strip(), self.make_cookie_token())
