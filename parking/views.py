import re

from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.forms import AuthenticationForm
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.crypto import constant_time_compare
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .decorators import admin_required, get_user_role, security_required
from .forms import (
    SecurityGuardCreateForm,
    SecurityGuardEditForm,
    SecurityPinForm,
    ShopAndVehicleEditForm,
    ShopAndVehicleForm,
    VehicleForm,
)
from .models import ScanLog, SecurityPinConfig, Shop, UserProfile, Vehicle
from .utils import generate_vehicle_qr_sticker

REMEMBER_ME_EXPIRY_SECONDS = 60 * 60 * 24 * 30  # 30 days
GATE_PIN_COOKIE_NAME = 'mall_gate_pin_token'
GATE_PIN_COOKIE_MAX_AGE = 60 * 60 * 24 * 365  # 365 days


def _redirect_for_role(request, user):
    """Redirect an authenticated user to the dashboard matching their role."""
    role = get_user_role(user)
    if role == UserProfile.Role.ADMIN or user.is_superuser:
        return redirect('admin_dashboard')
    if role == UserProfile.Role.SECURITY:
        return redirect('security_dashboard')
    return render(request, 'parking/access_denied.html', status=403)


def home_view(request):
    """Route root traffic to login or the authenticated user's role dashboard."""
    if request.user.is_authenticated:
        return _redirect_for_role(request, request.user)
    return redirect('login')


def login_view(request):
    """Authenticate user and redirect to role-appropriate dashboard."""
    if request.user.is_authenticated:
        return _redirect_for_role(request, request.user)

    form = AuthenticationForm(request, data=request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = form.get_user()
        login(request, user)
        if request.POST.get('remember_me'):
            request.session.set_expiry(REMEMBER_ME_EXPIRY_SECONDS)
        else:
            request.session.set_expiry(0)

        next_url = request.POST.get('next') or request.GET.get('next')
        if next_url and url_has_allowed_host_and_scheme(
            next_url, allowed_hosts={request.get_host()}
        ):
            return redirect(next_url)
        return _redirect_for_role(request, user)

    return render(
        request,
        'parking/login.html',
        {
            'form': form,
            'next': request.GET.get('next', ''),
        },
    )


@require_POST
def logout_view(request):
    """Log out the current user and return to the login page."""
    logout(request)
    messages.info(request, 'You have been logged out.')
    return redirect('login')


@admin_required
def admin_dashboard(request):
    """Mall Management dashboard with summary metrics and searchable shop/vehicle table."""
    query = request.GET.get('q', '').strip()
    selected_floor = request.GET.get('floor', '').strip()
    selected_type = request.GET.get('vehicle_type', '').strip()

    vehicles = Vehicle.objects.select_related('shop').all()
    if query:
        vehicles = vehicles.filter(
            Q(shop__shop_name__icontains=query)
            | Q(shop__owner_name__icontains=query)
            | Q(shop__phone_number__icontains=query)
            | Q(shop__secondary_phone__icontains=query)
            | Q(vehicle_number__icontains=query)
        )
    if selected_floor:
        vehicles = vehicles.filter(shop__floor=selected_floor)
    if selected_type:
        vehicles = vehicles.filter(vehicle_type=selected_type)

    shops_without_vehicles = Shop.objects.filter(vehicles__isnull=True)
    if query:
        shops_without_vehicles = shops_without_vehicles.filter(
            Q(shop_name__icontains=query)
            | Q(owner_name__icontains=query)
            | Q(phone_number__icontains=query)
            | Q(secondary_phone__icontains=query)
        )
    if selected_floor:
        shops_without_vehicles = shops_without_vehicles.filter(floor=selected_floor)
    if selected_type:
        shops_without_vehicles = shops_without_vehicles.none()

    floors = (
        Shop.objects.values_list('floor', flat=True)
        .distinct()
        .order_by('floor')
    )

    recent_scans = ScanLog.objects.select_related(
        'vehicle', 'vehicle__shop', 'scanned_by'
    )[:20]

    gate_pin_config = SecurityPinConfig.get_active_config()

    context = {
        'total_shops': Shop.objects.count(),
        'total_vehicles': Vehicle.objects.count(),
        'active_guards': UserProfile.objects.filter(
            role=UserProfile.Role.SECURITY,
            user__is_active=True,
        ).count(),
        'vehicles': vehicles,
        'shops_without_vehicles': shops_without_vehicles,
        'recent_scans': recent_scans,
        'gate_pin_config': gate_pin_config,
        'gate_pin_form': SecurityPinForm(initial={'pin': gate_pin_config.pin}),
        'floors': floors,
        'vehicle_types': Vehicle.VehicleType.choices,
        'query': query,
        'selected_floor': selected_floor,
        'selected_type': selected_type,
    }
    return render(request, 'parking/admin_dashboard.html', context)


@admin_required
def register_shop(request):
    """Register a new shop along with its first vehicle and generate its QR sticker."""
    form = ShopAndVehicleForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        shop, vehicle = form.save(request=request)
        messages.success(
            request,
            f'Registered {shop.shop_name} ({shop.floor} Floor) and generated QR sticker for {vehicle.vehicle_number}.',
        )
        return redirect('qr_preview', vehicle_id=vehicle.pk)

    return render(request, 'parking/register_shop.html', {'form': form})


@admin_required
def add_vehicle(request, shop_id):
    """Add an additional vehicle to an existing registered shop."""
    shop = get_object_or_404(Shop, pk=shop_id)
    form = VehicleForm(request.POST or None, shop=shop)
    if request.method == 'POST' and form.is_valid():
        vehicle = form.save(shop=shop, request=request)
        messages.success(
            request,
            f'Added vehicle {vehicle.vehicle_number} to {shop.shop_name} and generated QR sticker.',
        )
        return redirect('qr_preview', vehicle_id=vehicle.pk)

    return render(
        request,
        'parking/add_vehicle.html',
        {
            'shop': shop,
            'form': form,
            'existing_vehicles': shop.vehicles.all(),
        },
    )


@admin_required
def qr_preview(request, vehicle_id):
    """Display printable and downloadable QR sticker for a registered vehicle."""
    vehicle = get_object_or_404(Vehicle.objects.select_related('shop'), pk=vehicle_id)
    if not vehicle.qr_code:
        generate_vehicle_qr_sticker(vehicle, request)

    verify_url = request.build_absolute_uri(
        reverse('verify_vehicle', args=[vehicle.qr_token])
    )
    return render(
        request,
        'parking/qr_preview.html',
        {
            'vehicle': vehicle,
            'verify_url': verify_url,
        },
    )


@admin_required
def edit_vehicle(request, vehicle_id):
    """Edit shop and vehicle details for a registered entry; regenerate QR if plate changes."""
    vehicle = get_object_or_404(Vehicle.objects.select_related('shop'), pk=vehicle_id)
    form = ShopAndVehicleEditForm(request.POST or None, vehicle=vehicle)
    if request.method == 'POST' and form.is_valid():
        updated_vehicle = form.save(request=request)
        messages.success(
            request,
            f'Updated {updated_vehicle.shop.shop_name} and vehicle {updated_vehicle.vehicle_number}.',
        )
        return redirect('admin_dashboard')

    return render(
        request,
        'parking/edit_vehicle.html',
        {
            'form': form,
            'vehicle': vehicle,
        },
    )


@admin_required
@require_POST
def delete_vehicle(request, vehicle_id):
    """Delete a registered vehicle and its QR code image file."""
    vehicle = get_object_or_404(Vehicle, pk=vehicle_id)
    vehicle_number = vehicle.vehicle_number
    if vehicle.qr_code:
        vehicle.qr_code.delete(save=False)
    vehicle.delete()
    messages.success(
        request,
        f'Deleted vehicle {vehicle_number} and its QR code.',
    )
    return redirect('admin_dashboard')


@security_required
def security_dashboard(request):
    """Security Staff dashboard for manual plate search and in-app QR scanning."""
    query = request.GET.get('q', '').strip()
    results = Vehicle.objects.none()
    if query:
        compact_query = re.sub(r'[\s-]+', '', query)
        results = Vehicle.objects.select_related('shop').filter(
            Q(vehicle_number__icontains=query)
            | Q(vehicle_number__icontains=compact_query)
            | Q(shop__shop_name__icontains=query)
        )

    return render(
        request,
        'parking/security_dashboard.html',
        {
            'query': query,
            'results': results,
            'total_active_vehicles': Vehicle.objects.filter(is_active=True).count(),
        },
    )


def _has_valid_gate_access(request) -> bool:
    """Allow access via valid Gate PIN cookie (no session dependency) or Security/Admin login."""
    gate_pin_config = SecurityPinConfig.get_active_config()
    if gate_pin_config.is_valid_cookie(request.COOKIES.get(GATE_PIN_COOKIE_NAME)):
        return True

    if request.user.is_authenticated:
        role = get_user_role(request.user)
        if role in (UserProfile.Role.SECURITY, UserProfile.Role.ADMIN) or request.user.is_superuser:
            return True

    return False


def verify_vehicle(request, qr_token):
    """
    Verify a scanned QR token.

    Prompts for the Security Gate PIN when opened without an active Security/Admin
    session or valid device PIN cookie, then remembers the device via long-lived
    cookie and versioned localStorage fallback.
    """
    gate_pin_config = SecurityPinConfig.get_active_config()
    pin_version = gate_pin_config.get_pin_version()

    if not _has_valid_gate_access(request):
        error = ''
        if request.method == 'POST':
            entered_pin = request.POST.get('pin', '').strip()
            entered_token = request.POST.get('gate_token', '').strip()
            pin_matches = bool(
                entered_pin and constant_time_compare(entered_pin, gate_pin_config.pin)
            )
            token_matches = gate_pin_config.is_valid_cookie(entered_token)

            if pin_matches or token_matches:
                response = redirect('verify_vehicle', qr_token=qr_token)
                response.set_cookie(
                    GATE_PIN_COOKIE_NAME,
                    gate_pin_config.make_cookie_token(),
                    max_age=GATE_PIN_COOKIE_MAX_AGE,
                    path='/',
                    secure=request.is_secure(),
                    httponly=True,
                    samesite='Lax',
                )
                return response
            error = 'Incorrect Security Gate PIN. Please try again.'

        return render(
            request,
            'parking/verify_pin.html',
            {
                'error': error,
                'pin_version': pin_version,
            },
        )

    vehicle = Vehicle.objects.select_related('shop').filter(qr_token=qr_token).first()
    whatsapp_url = ''
    if vehicle:
        ScanLog.objects.create(
            vehicle=vehicle,
            scanned_by=request.user if request.user.is_authenticated else None,
        )
        if vehicle.shop.phone_number:
            digits = re.sub(r'\D', '', vehicle.shop.phone_number)
            if digits:
                whatsapp_url = f'https://wa.me/{digits}'

    return render(
        request,
        'parking/verify_vehicle.html',
        {
            'vehicle': vehicle,
            'is_valid': bool(vehicle and vehicle.is_active),
            'whatsapp_url': whatsapp_url,
            'gate_pin_version': pin_version,
            'gate_pin_token': gate_pin_config.make_cookie_token(),
        },
    )


@admin_required
def manage_security(request):
    """Allow Mall Management (ADMIN) to create and manage Security Guard accounts."""
    form = SecurityGuardCreateForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        guard_user = form.save()
        messages.success(
            request,
            f'Created security guard account "{guard_user.username}".',
        )
        return redirect('manage_security')

    gate_pin_config = SecurityPinConfig.get_active_config()
    security_profiles = (
        UserProfile.objects.select_related('user')
        .filter(role=UserProfile.Role.SECURITY)
        .order_by('-user__date_joined')
    )
    return render(
        request,
        'parking/manage_security.html',
        {
            'form': form,
            'security_profiles': security_profiles,
            'gate_pin_config': gate_pin_config,
            'gate_pin_form': SecurityPinForm(initial={'pin': gate_pin_config.pin}),
        },
    )


@admin_required
@require_POST
def update_gate_pin(request):
    """Update the global Security Gate PIN from Admin Dashboard or Manage Security page."""
    form = SecurityPinForm(request.POST)
    next_url = request.POST.get('next', '')
    redirect_target = (
        next_url
        if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()})
        else reverse('admin_dashboard')
    )

    if form.is_valid():
        config = SecurityPinConfig.get_active_config()
        config.pin = form.cleaned_data['pin']
        config.save()
        messages.success(
            request,
            f'Security Gate PIN updated to "{config.pin}". Devices will be prompted for the new PIN on their next scan.',
        )
    else:
        for err in form.errors.get('pin', []):
            messages.error(request, err)

    return redirect(redirect_target)


@admin_required
@require_POST
def toggle_security_status(request, user_id):
    """Activate or deactivate a Security Guard user's login access."""
    profile = get_object_or_404(
        UserProfile.objects.select_related('user'),
        user_id=user_id,
        role=UserProfile.Role.SECURITY,
    )
    guard_user = profile.user
    guard_user.is_active = not guard_user.is_active
    guard_user.save(update_fields=['is_active'])

    state_label = 'activated' if guard_user.is_active else 'deactivated'
    messages.success(
        request,
        f'Security guard "{guard_user.username}" has been {state_label}.',
    )
    return redirect('manage_security')


@admin_required
def edit_security_guard(request, user_id):
    """Allow Mall Management (ADMIN) to edit a Security Guard's details or reset password."""
    profile = get_object_or_404(
        UserProfile.objects.select_related('user'),
        user_id=user_id,
        role=UserProfile.Role.SECURITY,
    )
    guard_user = profile.user
    form = SecurityGuardEditForm(request.POST or None, guard_user=guard_user)
    if request.method == 'POST' and form.is_valid():
        updated_guard = form.save()
        messages.success(
            request,
            f'Updated security guard "{updated_guard.username}".',
        )
        return redirect('manage_security')

    return render(
        request,
        'parking/edit_security_guard.html',
        {
            'form': form,
            'guard_user': guard_user,
        },
    )


def custom_permission_denied_view(request, exception=None):
    """Render custom 403 Access Denied page."""
    return render(request, 'parking/access_denied.html', status=403)


def custom_page_not_found_view(request, exception=None):
    """Render custom 404 Not Found page."""
    return render(request, 'parking/404.html', status=404)
