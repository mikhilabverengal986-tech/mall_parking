from django.contrib import admin

from .models import ScanLog, SecurityPinConfig, Shop, UserProfile, Vehicle


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'role', 'phone_number')
    list_filter = ('role',)
    search_fields = ('user__username', 'user__email', 'phone_number')


@admin.register(Shop)
class ShopAdmin(admin.ModelAdmin):
    list_display = ('shop_name', 'floor', 'owner_name', 'phone_number', 'secondary_phone', 'created_at')
    list_filter = ('floor',)
    search_fields = ('shop_name', 'owner_name', 'phone_number', 'secondary_phone')


@admin.register(Vehicle)
class VehicleAdmin(admin.ModelAdmin):
    list_display = ('vehicle_number', 'vehicle_type', 'shop', 'is_active', 'qr_token', 'created_at')
    list_filter = ('vehicle_type', 'is_active', 'shop__floor')
    search_fields = ('vehicle_number', 'shop__shop_name')
    readonly_fields = ('qr_token', 'created_at')


@admin.register(ScanLog)
class ScanLogAdmin(admin.ModelAdmin):
    list_display = ('vehicle', 'scanned_by', 'scanned_at')
    list_filter = ('scanned_at', 'vehicle__shop__floor')
    search_fields = ('vehicle__vehicle_number', 'vehicle__shop__shop_name', 'scanned_by__username')
    readonly_fields = ('vehicle', 'scanned_by', 'scanned_at')


@admin.register(SecurityPinConfig)
class SecurityPinConfigAdmin(admin.ModelAdmin):
    list_display = ('pin', 'updated_at')
