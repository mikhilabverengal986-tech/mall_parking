from django import forms
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.db import transaction

from .models import SecurityPinConfig, Shop, UserProfile, Vehicle
from .utils import generate_vehicle_qr_sticker

INPUT_CSS = (
    'w-full rounded-lg border border-slate-300 bg-white px-3.5 py-2.5 text-sm '
    'text-slate-900 placeholder-slate-400 shadow-sm '
    'focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/20'
)


class ShopAndVehicleForm(forms.Form):
    """Single form to register a new Shop together with its first Vehicle."""

    shop_name = forms.CharField(
        max_length=150,
        label='Shop Name',
        widget=forms.TextInput(attrs={'class': INPUT_CSS, 'placeholder': 'e.g. Urban Threads'}),
    )
    floor = forms.CharField(
        max_length=50,
        label='Floor',
        widget=forms.TextInput(attrs={'class': INPUT_CSS, 'placeholder': 'e.g. Ground'}),
    )
    owner_name = forms.CharField(
        max_length=150,
        label='Owner Name',
        widget=forms.TextInput(attrs={'class': INPUT_CSS, 'placeholder': 'e.g. Priya Sharma'}),
    )
    phone_number = forms.CharField(
        max_length=20,
        label='Phone Number',
        widget=forms.TextInput(attrs={'class': INPUT_CSS, 'placeholder': 'e.g. +91 9876543210'}),
    )
    secondary_phone = forms.CharField(
        max_length=20,
        required=False,
        label='Secondary Phone Number (Optional)',
        widget=forms.TextInput(attrs={'class': INPUT_CSS, 'placeholder': 'e.g. +91 9123456789'}),
    )

    vehicle_number = forms.CharField(
        max_length=20,
        label='First Vehicle Number',
        widget=forms.TextInput(
            attrs={'class': f'{INPUT_CSS} uppercase', 'placeholder': 'e.g. MH12AB1234'}
        ),
    )
    vehicle_type = forms.ChoiceField(
        choices=Vehicle.VehicleType.choices,
        label='Vehicle Type',
        widget=forms.Select(attrs={'class': INPUT_CSS}),
    )

    def clean_vehicle_number(self):
        vehicle_number = self.cleaned_data['vehicle_number'].strip().upper()
        if Vehicle.objects.filter(vehicle_number__iexact=vehicle_number).exists():
            raise forms.ValidationError(
                f'Vehicle "{vehicle_number}" is already registered.'
            )
        return vehicle_number

    @transaction.atomic
    def save(self, request=None) -> tuple[Shop, Vehicle]:
        shop = Shop.objects.create(
            shop_name=self.cleaned_data['shop_name'].strip(),
            floor=self.cleaned_data['floor'].strip(),
            owner_name=self.cleaned_data['owner_name'].strip(),
            phone_number=self.cleaned_data['phone_number'].strip(),
            secondary_phone=(self.cleaned_data.get('secondary_phone') or '').strip() or None,
        )
        vehicle = Vehicle(
            shop=shop,
            vehicle_number=self.cleaned_data['vehicle_number'],
            vehicle_type=self.cleaned_data['vehicle_type'],
        )
        vehicle._skip_qr_signal = True
        vehicle.save()
        generate_vehicle_qr_sticker(vehicle, request)
        return shop, vehicle


class VehicleForm(forms.ModelForm):
    """Form to register an additional vehicle for an existing Shop."""

    secondary_phone = forms.CharField(
        max_length=20,
        required=False,
        label='Secondary Phone Number (Optional)',
        widget=forms.TextInput(attrs={'class': INPUT_CSS, 'placeholder': 'e.g. +91 9123456789'}),
    )

    class Meta:
        model = Vehicle
        fields = ['vehicle_number', 'vehicle_type']
        widgets = {
            'vehicle_number': forms.TextInput(
                attrs={'class': f'{INPUT_CSS} uppercase', 'placeholder': 'e.g. MH12CD5678'}
            ),
            'vehicle_type': forms.Select(attrs={'class': INPUT_CSS}),
        }

    def __init__(self, *args, shop: Shop | None = None, **kwargs):
        if shop is not None and 'initial' not in kwargs:
            kwargs['initial'] = {'secondary_phone': shop.secondary_phone or ''}
        super().__init__(*args, **kwargs)

    def clean_vehicle_number(self):
        vehicle_number = self.cleaned_data['vehicle_number'].strip().upper()
        if Vehicle.objects.filter(vehicle_number__iexact=vehicle_number).exists():
            raise forms.ValidationError(
                f'Vehicle "{vehicle_number}" is already registered.'
            )
        return vehicle_number

    @transaction.atomic
    def save(self, shop: Shop, request=None, commit: bool = True) -> Vehicle:
        vehicle = super().save(commit=False)
        vehicle.shop = shop
        vehicle._skip_qr_signal = True
        if commit:
            new_secondary = (self.cleaned_data.get('secondary_phone') or '').strip() or None
            if new_secondary != shop.secondary_phone:
                shop.secondary_phone = new_secondary
                shop.save(update_fields=['secondary_phone'])
            vehicle.save()
            generate_vehicle_qr_sticker(vehicle, request)
        return vehicle


class ShopAndVehicleEditForm(forms.Form):
    """Edit both Shop details and Vehicle details for a registered vehicle entry."""

    shop_name = forms.CharField(
        max_length=150,
        label='Shop Name',
        widget=forms.TextInput(attrs={'class': INPUT_CSS}),
    )
    floor = forms.CharField(
        max_length=50,
        label='Floor',
        widget=forms.TextInput(attrs={'class': INPUT_CSS}),
    )
    owner_name = forms.CharField(
        max_length=150,
        label='Owner Name',
        widget=forms.TextInput(attrs={'class': INPUT_CSS}),
    )
    phone_number = forms.CharField(
        max_length=20,
        label='Phone Number',
        widget=forms.TextInput(attrs={'class': INPUT_CSS}),
    )
    secondary_phone = forms.CharField(
        max_length=20,
        required=False,
        label='Secondary Phone Number (Optional)',
        widget=forms.TextInput(attrs={'class': INPUT_CSS, 'placeholder': 'e.g. +91 9123456789'}),
    )
    vehicle_number = forms.CharField(
        max_length=20,
        label='Vehicle Number',
        widget=forms.TextInput(attrs={'class': f'{INPUT_CSS} uppercase'}),
    )
    vehicle_type = forms.ChoiceField(
        choices=Vehicle.VehicleType.choices,
        label='Vehicle Type',
        widget=forms.Select(attrs={'class': INPUT_CSS}),
    )

    def __init__(self, *args, vehicle: Vehicle, **kwargs):
        self.vehicle = vehicle
        self.shop = vehicle.shop
        if 'initial' not in kwargs:
            kwargs['initial'] = {
                'shop_name': self.shop.shop_name,
                'floor': self.shop.floor,
                'owner_name': self.shop.owner_name,
                'phone_number': self.shop.phone_number,
                'secondary_phone': self.shop.secondary_phone or '',
                'vehicle_number': self.vehicle.vehicle_number,
                'vehicle_type': self.vehicle.vehicle_type,
            }
        super().__init__(*args, **kwargs)

    def clean_vehicle_number(self):
        vehicle_number = self.cleaned_data['vehicle_number'].strip().upper()
        if (
            Vehicle.objects.filter(vehicle_number__iexact=vehicle_number)
            .exclude(pk=self.vehicle.pk)
            .exists()
        ):
            raise forms.ValidationError(
                f'Vehicle "{vehicle_number}" is already registered.'
            )
        return vehicle_number

    @transaction.atomic
    def save(self, request=None) -> Vehicle:
        self.shop.shop_name = self.cleaned_data['shop_name'].strip()
        self.shop.floor = self.cleaned_data['floor'].strip()
        self.shop.owner_name = self.cleaned_data['owner_name'].strip()
        self.shop.phone_number = self.cleaned_data['phone_number'].strip()
        self.shop.secondary_phone = (
            (self.cleaned_data.get('secondary_phone') or '').strip() or None
        )
        self.shop.save()

        new_vehicle_number = self.cleaned_data['vehicle_number']
        plate_changed = self.vehicle.vehicle_number != new_vehicle_number

        self.vehicle.vehicle_number = new_vehicle_number
        self.vehicle.vehicle_type = self.cleaned_data['vehicle_type']
        self.vehicle.save()

        if plate_changed or not self.vehicle.qr_code:
            generate_vehicle_qr_sticker(self.vehicle, request)

        return self.vehicle


class SecurityGuardCreateForm(forms.Form):
    """Form for Mall Management (ADMIN) to create a Security Guard account."""

    full_name = forms.CharField(
        max_length=150,
        label='Full Name',
        widget=forms.TextInput(
            attrs={'class': INPUT_CSS, 'placeholder': 'e.g. Rajesh Kumar'}
        ),
    )
    username = forms.CharField(
        max_length=150,
        label='Username',
        widget=forms.TextInput(
            attrs={'class': INPUT_CSS, 'placeholder': 'e.g. guard_rajesh'}
        ),
    )
    phone_number = forms.CharField(
        max_length=20,
        required=False,
        label='Phone Number',
        widget=forms.TextInput(
            attrs={'class': INPUT_CSS, 'placeholder': 'e.g. +91 9876543210'}
        ),
    )
    password = forms.CharField(
        label='Password',
        widget=forms.PasswordInput(
            attrs={'class': INPUT_CSS, 'placeholder': 'Minimum 8 characters'}
        ),
    )

    def clean_username(self):
        username = self.cleaned_data['username'].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError(
                f'Username "{username}" is already taken.'
            )
        return username

    def clean_password(self):
        password = self.cleaned_data['password']
        validate_password(password)
        return password

    @transaction.atomic
    def save(self) -> User:
        full_name = self.cleaned_data['full_name'].strip()
        parts = full_name.split(maxsplit=1)
        first_name = parts[0] if parts else ''
        last_name = parts[1] if len(parts) > 1 else ''

        user = User.objects.create_user(
            username=self.cleaned_data['username'],
            password=self.cleaned_data['password'],
            first_name=first_name,
            last_name=last_name,
        )
        UserProfile.objects.update_or_create(
            user=user,
            defaults={
                'role': UserProfile.Role.SECURITY,
                'phone_number': self.cleaned_data['phone_number'].strip(),
            },
        )
        return user


class SecurityGuardEditForm(forms.Form):
    """Form for Mall Management (ADMIN) to update an existing Security Guard account."""

    full_name = forms.CharField(
        max_length=150,
        label='Full Name',
        widget=forms.TextInput(
            attrs={'class': INPUT_CSS, 'placeholder': 'e.g. Rajesh Kumar'}
        ),
    )
    username = forms.CharField(
        max_length=150,
        label='Username',
        widget=forms.TextInput(
            attrs={'class': INPUT_CSS, 'placeholder': 'e.g. guard_rajesh'}
        ),
    )
    phone_number = forms.CharField(
        max_length=20,
        required=False,
        label='Phone Number',
        widget=forms.TextInput(
            attrs={'class': INPUT_CSS, 'placeholder': 'e.g. +91 9876543210'}
        ),
    )
    new_password = forms.CharField(
        required=False,
        label='New Password (Optional)',
        widget=forms.PasswordInput(
            attrs={
                'class': INPUT_CSS,
                'placeholder': 'Leave blank to keep existing password',
            }
        ),
    )

    def __init__(self, *args, guard_user: User, **kwargs):
        self.guard_user = guard_user
        if 'initial' not in kwargs:
            profile, _ = UserProfile.objects.get_or_create(
                user=guard_user,
                defaults={'role': UserProfile.Role.SECURITY},
            )
            kwargs['initial'] = {
                'full_name': guard_user.get_full_name() or guard_user.username,
                'username': guard_user.username,
                'phone_number': profile.phone_number,
            }
        super().__init__(*args, **kwargs)

    def clean_username(self):
        username = self.cleaned_data['username'].strip()
        if (
            User.objects.filter(username__iexact=username)
            .exclude(pk=self.guard_user.pk)
            .exists()
        ):
            raise forms.ValidationError(
                f'Username "{username}" is already taken.'
            )
        return username

    def clean_new_password(self):
        new_password = self.cleaned_data.get('new_password', '')
        if new_password:
            validate_password(new_password, user=self.guard_user)
        return new_password

    @transaction.atomic
    def save(self) -> User:
        full_name = self.cleaned_data['full_name'].strip()
        parts = full_name.split(maxsplit=1)
        self.guard_user.first_name = parts[0] if parts else ''
        self.guard_user.last_name = parts[1] if len(parts) > 1 else ''
        self.guard_user.username = self.cleaned_data['username']

        new_password = self.cleaned_data.get('new_password', '')
        if new_password:
            self.guard_user.set_password(new_password)

        self.guard_user.save()

        UserProfile.objects.update_or_create(
            user=self.guard_user,
            defaults={
                'role': UserProfile.Role.SECURITY,
                'phone_number': self.cleaned_data['phone_number'].strip(),
            },
        )
        return self.guard_user


class SecurityPinForm(forms.Form):
    """Form for Mall Management (ADMIN) to configure the Security Gate PIN."""

    pin = forms.CharField(
        min_length=4,
        max_length=20,
        label='Security Gate PIN',
        widget=forms.TextInput(
            attrs={
                'class': INPUT_CSS,
                'placeholder': 'e.g. 1234',
                'autocomplete': 'off',
            }
        ),
    )

    def clean_pin(self):
        pin = self.cleaned_data['pin'].strip()
        if len(pin) < 4:
            raise forms.ValidationError('PIN must be at least 4 characters.')
        return pin
