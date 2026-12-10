import shutil
import tempfile
import uuid
from unittest.mock import patch

from django.conf import settings
from django.contrib import admin
from django.contrib.auth.models import AnonymousUser, User
from django.core.management import call_command
from django.template.loader import render_to_string
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from PIL import Image

from .models import ScanLog, SecurityPinConfig, Shop, UserProfile, Vehicle
from .utils import generate_vehicle_qr_sticker


class UserProfileSignalTests(TestCase):
    def test_regular_user_defaults_to_security_role(self):
        user = User.objects.create_user(username='guard1', password='password123')
        self.assertTrue(hasattr(user, 'profile'))
        self.assertEqual(user.profile.role, UserProfile.Role.SECURITY)

    def test_superuser_defaults_to_admin_role(self):
        superuser = User.objects.create_superuser(
            username='malladmin',
            email='admin@example.com',
            password='password123',
        )
        self.assertTrue(hasattr(superuser, 'profile'))
        self.assertEqual(superuser.profile.role, UserProfile.Role.ADMIN)


class ShopAndVehicleModelTests(TestCase):
    def setUp(self):
        self.temp_media = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.temp_media, ignore_errors=True)

    def test_create_shop_and_vehicle_generates_qr_sticker(self):
        with override_settings(MEDIA_ROOT=self.temp_media):
            shop = Shop.objects.create(
                shop_name='Coffee Corner',
                floor='Ground',
                owner_name='Alex Smith',
                phone_number='555-0101',
            )
            vehicle = Vehicle.objects.create(
                shop=shop,
                vehicle_number='ABC-1234',
                vehicle_type=Vehicle.VehicleType.CAR,
            )
            vehicle.refresh_from_db()
            self.assertEqual(vehicle.shop, shop)
            self.assertIn(vehicle, shop.vehicles.all())
            self.assertIsInstance(vehicle.qr_token, uuid.UUID)
            self.assertTrue(vehicle.is_active)
            self.assertTrue(bool(vehicle.qr_code))
            self.assertIn('qr_ABC-1234.png', vehicle.qr_code.name)

            with Image.open(vehicle.qr_code.path) as img:
                self.assertEqual(img.size, (600, 620))
                self.assertEqual(img.getpixel((300, 4))[:3], (255, 107, 0))
                self.assertEqual(img.getpixel((4, 300))[:3], (255, 107, 0))
                self.assertEqual(img.getpixel((300, 615))[:3], (0, 128, 0))
                self.assertEqual(img.getpixel((595, 300))[:3], (0, 128, 0))


class AdminAndConfigTests(TestCase):
    def test_models_registered_in_admin(self):
        self.assertIn(UserProfile, admin.site._registry)
        self.assertIn(Shop, admin.site._registry)
        self.assertIn(Vehicle, admin.site._registry)

    def test_media_and_static_settings(self):
        self.assertEqual(settings.MEDIA_URL, '/media/')
        self.assertEqual(settings.STATIC_URL, '/static/')
        self.assertEqual(settings.MEDIA_ROOT, settings.BASE_DIR / 'media')

    def test_base_template_renders_role_links(self):
        factory = RequestFactory()

        anon_req = factory.get('/')
        anon_req.user = AnonymousUser()
        anon_html = render_to_string('base.html', request=anon_req)
        self.assertIn('Login', anon_html)

        sec_user = User.objects.create_user(username='sec1', password='password123')
        sec_req = factory.get('/')
        sec_req.user = sec_user
        sec_html = render_to_string('base.html', request=sec_req)
        self.assertIn('Scanner & Search', sec_html)
        self.assertNotIn('Admin Panel', sec_html)

        adm_user = User.objects.create_superuser(
            username='adm1', email='a@example.com', password='password123'
        )
        adm_req = factory.get('/')
        adm_req.user = adm_user
        adm_html = render_to_string('base.html', request=adm_req)
        self.assertIn('Dashboard', adm_html)
        self.assertIn('Register Shop', adm_html)
        self.assertIn('Manage Security Staff', adm_html)
        self.assertNotIn('Admin Panel', adm_html)

    def test_admin_url_still_accessible_directly(self):
        resp = self.client.get('/admin/')
        self.assertEqual(resp.status_code, 302)


class AuthAndWorkflowTests(TestCase):
    def setUp(self):
        self.temp_media = tempfile.mkdtemp()
        self.admin_user = User.objects.create_superuser(
            username='admin_user',
            email='admin@mall.com',
            password='password123',
        )
        self.security_user = User.objects.create_user(
            username='guard_user',
            password='password123',
        )

    def tearDown(self):
        shutil.rmtree(self.temp_media, ignore_errors=True)

    def test_login_redirects_by_role(self):
        resp_admin = self.client.post(
            reverse('login'),
            {'username': 'admin_user', 'password': 'password123'},
        )
        self.assertRedirects(resp_admin, reverse('admin_dashboard'))
        self.client.post(reverse('logout'))

        resp_sec = self.client.post(
            reverse('login'),
            {'username': 'guard_user', 'password': 'password123'},
        )
        self.assertRedirects(resp_sec, reverse('security_dashboard'))

    def test_admin_required_blocks_security_and_anonymous(self):
        anon_resp = self.client.get(reverse('admin_dashboard'))
        self.assertEqual(anon_resp.status_code, 302)
        self.assertIn(reverse('login'), anon_resp.url)

        self.client.login(username='guard_user', password='password123')
        sec_resp = self.client.get(reverse('admin_dashboard'))
        self.assertEqual(sec_resp.status_code, 403)

    def test_register_shop_add_vehicle_and_qr_preview(self):
        with override_settings(MEDIA_ROOT=self.temp_media):
            self.client.login(username='admin_user', password='password123')

            reg_resp = self.client.post(
                reverse('register_shop'),
                {
                    'shop_name': 'Book Haven',
                    'floor': 'First',
                    'owner_name': 'Jane Doe',
                    'phone_number': '555-9900',
                    'secondary_phone': '555-7788',
                    'vehicle_number': 'mh12ab1234',
                    'vehicle_type': Vehicle.VehicleType.SUV,
                },
            )
            shop = Shop.objects.get(shop_name='Book Haven')
            self.assertEqual(shop.secondary_phone, '555-7788')
            vehicle = Vehicle.objects.get(vehicle_number='MH12AB1234')
            self.assertRedirects(reg_resp, reverse('qr_preview', args=[vehicle.pk]))
            self.assertTrue(bool(vehicle.qr_code))

            with Image.open(vehicle.qr_code.path) as img:
                self.assertEqual(img.size, (600, 620))
                self.assertEqual(img.getpixel((300, 4))[:3], (255, 107, 0))
                self.assertEqual(img.getpixel((4, 300))[:3], (255, 107, 0))
                self.assertEqual(img.getpixel((300, 615))[:3], (0, 128, 0))
                self.assertEqual(img.getpixel((595, 300))[:3], (0, 128, 0))

            add_resp = self.client.post(
                reverse('add_vehicle', args=[shop.pk]),
                {
                    'vehicle_number': 'mh12cd5678',
                    'vehicle_type': Vehicle.VehicleType.BIKE,
                    'secondary_phone': '555-7799',
                },
            )
            shop.refresh_from_db()
            self.assertEqual(shop.secondary_phone, '555-7799')
            vehicle2 = Vehicle.objects.get(vehicle_number='MH12CD5678')
            self.assertRedirects(add_resp, reverse('qr_preview', args=[vehicle2.pk]))

            preview_resp = self.client.get(reverse('qr_preview', args=[vehicle.pk]))
            self.assertEqual(preview_resp.status_code, 200)
            self.assertContains(preview_resp, '555-7799')
            self.assertContains(preview_resp, 'Download PNG')
            self.assertContains(preview_resp, 'window.print()')

            dash_resp = self.client.get(reverse('admin_dashboard'), {'q': 'MH12CD5678'})
            self.assertEqual(dash_resp.status_code, 200)
            self.assertContains(dash_resp, 'Book Haven')
            self.assertContains(dash_resp, '555-7799')
            self.assertContains(dash_resp, 'MH12CD5678')
            self.assertNotContains(dash_resp, 'MH12AB1234')

            sec_lookup = self.client.get(reverse('security_dashboard'), {'q': 'MH12AB1234'})
            self.assertContains(sec_lookup, '555-7799')

            verify_resp = self.client.get(reverse('verify_vehicle', args=[vehicle.qr_token]))
            self.assertEqual(verify_resp.status_code, 200)
            self.assertContains(verify_resp, 'AUTHORIZED SHOP VEHICLE')
            self.assertContains(verify_resp, 'MH12AB1234')
            self.assertContains(verify_resp, 'tel:555-7799')
            self.assertContains(verify_resp, 'Call Secondary')

    def test_edit_and_delete_vehicle_and_shop(self):
        with override_settings(MEDIA_ROOT=self.temp_media):
            shop = Shop.objects.create(
                shop_name='Old Shop',
                floor='Ground',
                owner_name='Old Owner',
                phone_number='1112223333',
            )
            vehicle = Vehicle.objects.create(
                shop=shop,
                vehicle_number='MH12OLD111',
                vehicle_type=Vehicle.VehicleType.CAR,
            )
            old_qr_name = vehicle.qr_code.name

            self.client.login(username='guard_user', password='password123')
            self.assertEqual(
                self.client.get(reverse('edit_vehicle', args=[vehicle.pk])).status_code,
                403,
            )
            self.assertEqual(
                self.client.post(reverse('delete_vehicle', args=[vehicle.pk])).status_code,
                403,
            )
            self.client.post(reverse('logout'))

            self.client.login(username='admin_user', password='password123')
            dash = self.client.get(reverse('admin_dashboard'))
            self.assertContains(dash, reverse('edit_vehicle', args=[vehicle.pk]))
            self.assertContains(dash, reverse('delete_vehicle', args=[vehicle.pk]))
            self.assertContains(dash, "confirm('Are you sure you want to delete this vehicle?')")

            edit_resp = self.client.post(
                reverse('edit_vehicle', args=[vehicle.pk]),
                {
                    'shop_name': 'Updated Shop',
                    'floor': 'Second',
                    'owner_name': 'New Owner',
                    'phone_number': '9998887777',
                    'secondary_phone': '8887776666',
                    'vehicle_number': 'mh12new222',
                    'vehicle_type': Vehicle.VehicleType.SUV,
                },
            )
            self.assertRedirects(edit_resp, reverse('admin_dashboard'))
            shop.refresh_from_db()
            vehicle.refresh_from_db()
            self.assertEqual(shop.shop_name, 'Updated Shop')
            self.assertEqual(shop.floor, 'Second')
            self.assertEqual(shop.owner_name, 'New Owner')
            self.assertEqual(shop.phone_number, '9998887777')
            self.assertEqual(shop.secondary_phone, '8887776666')
            self.assertEqual(vehicle.vehicle_number, 'MH12NEW222')
            self.assertEqual(vehicle.vehicle_type, Vehicle.VehicleType.SUV)
            self.assertNotEqual(vehicle.qr_code.name, old_qr_name)
            self.assertIn('qr_MH12NEW222.png', vehicle.qr_code.name)

            new_qr_path = vehicle.qr_code.path
            self.assertEqual(
                self.client.get(reverse('delete_vehicle', args=[vehicle.pk])).status_code,
                405,
            )
            del_resp = self.client.post(
                reverse('delete_vehicle', args=[vehicle.pk]),
                follow=True,
            )
            self.assertRedirects(del_resp, reverse('admin_dashboard'))
            self.assertFalse(Vehicle.objects.filter(pk=vehicle.pk).exists())
            self.assertContains(del_resp, 'Deleted vehicle MH12NEW222')
            import os
            self.assertFalse(os.path.exists(new_qr_path))


class SecurityAndVerificationTests(TestCase):
    def setUp(self):
        self.temp_media = tempfile.mkdtemp()
        self.admin_user = User.objects.create_superuser(
            username='admin_mgr',
            email='mgr@mall.com',
            password='password123',
        )
        self.guard_user = User.objects.create_user(
            username='guard_one',
            password='password123',
        )
        self.unauthorized_user = User.objects.create_user(
            username='outsider',
            password='password123',
        )
        self.unauthorized_user.profile.role = 'CUSTOMER'
        self.unauthorized_user.profile.save(update_fields=['role'])

        with override_settings(MEDIA_ROOT=self.temp_media):
            self.shop = Shop.objects.create(
                shop_name='Spice Bazaar',
                floor='Second',
                owner_name='Arjun Nair',
                phone_number='+91 98765-43210',
            )
            self.vehicle = Vehicle.objects.create(
                shop=self.shop,
                vehicle_number='KL-10-AB-1234',
                vehicle_type=Vehicle.VehicleType.CAR,
            )

    def tearDown(self):
        shutil.rmtree(self.temp_media, ignore_errors=True)

    def test_verify_vehicle_prompts_gate_pin_and_remembers_device(self):
        verify_url = reverse('verify_vehicle', args=[self.vehicle.qr_token])

        # Without session or PIN cookie -> shows Gate PIN prompt, leaks no shop/owner details
        resp = self.client.get(verify_url)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Enter Security Gate PIN')
        self.assertNotContains(resp, 'Spice Bazaar')
        self.assertNotContains(resp, 'Arjun Nair')
        self.assertNotContains(resp, '98765')

        # Unauthorized logged-in user without PIN cookie also cannot see vehicle details
        self.client.login(username='outsider', password='password123')
        outsider_resp = self.client.get(verify_url)
        self.assertEqual(outsider_resp.status_code, 200)
        self.assertContains(outsider_resp, 'Enter Security Gate PIN')
        self.assertNotContains(outsider_resp, 'Spice Bazaar')
        self.client.post(reverse('logout'))

        # Wrong PIN -> rejected without leaking details
        bad_pin_resp = self.client.post(verify_url, {'pin': '9999'})
        self.assertEqual(bad_pin_resp.status_code, 200)
        self.assertContains(bad_pin_resp, 'Incorrect Security Gate PIN')
        self.assertNotContains(bad_pin_resp, 'Spice Bazaar')

        # Correct default PIN (1234) -> sets 365-day cookie and reveals card + logs scan
        good_pin_resp = self.client.post(verify_url, {'pin': '1234'})
        self.assertRedirects(good_pin_resp, verify_url, fetch_redirect_response=False)
        self.assertIn('mall_gate_pin_token', self.client.cookies)
        pin_cookie = self.client.cookies['mall_gate_pin_token']
        self.assertEqual(pin_cookie['max-age'], 60 * 60 * 24 * 365)
        self.assertEqual(pin_cookie['path'], '/')
        self.assertEqual(pin_cookie['samesite'], 'Lax')
        self.assertTrue(pin_cookie['httponly'])

        # Works purely from cookie without any Django sessionid
        cookie_only_client = self.client_class()
        cookie_only_client.cookies['mall_gate_pin_token'] = pin_cookie.value
        verified_resp = cookie_only_client.get(verify_url)
        self.assertEqual(verified_resp.status_code, 200)
        self.assertContains(verified_resp, 'AUTHORIZED SHOP VEHICLE')
        self.assertContains(verified_resp, 'Spice Bazaar')
        self.assertContains(verified_resp, 'mall_gate_token_')
        self.assertEqual(ScanLog.objects.filter(vehicle=self.vehicle, scanned_by__isnull=True).count(), 1)

        # Simulate Safari dropping cookies on cross-app launch -> localStorage gate_token auto-submits
        old_token = SecurityPinConfig.get_active_config().make_cookie_token()
        old_version = SecurityPinConfig.get_active_config().get_pin_version()
        fresh_safari_client = self.client_class()
        prompt_page = fresh_safari_client.get(verify_url)
        self.assertContains(prompt_page, f"const pinVersion = '{old_version}';")
        token_post = fresh_safari_client.post(verify_url, {'gate_token': old_token})
        self.assertRedirects(token_post, verify_url, fetch_redirect_response=False)
        self.assertIn('mall_gate_pin_token', fresh_safari_client.cookies)

        # Admin updates Gate PIN -> previous device cookie AND old gate_token are invalidated
        admin_client = self.client_class()
        admin_client.login(username='admin_mgr', password='password123')
        pin_update = admin_client.post(
            reverse('update_gate_pin'),
            {'pin': '5678', 'next': reverse('admin_dashboard')},
        )
        self.assertRedirects(pin_update, reverse('admin_dashboard'))
        self.assertEqual(SecurityPinConfig.get_active_config().pin, '5678')
        self.assertNotEqual(SecurityPinConfig.get_active_config().get_pin_version(), old_version)

        reprompt_resp = self.client.get(verify_url)
        self.assertContains(reprompt_resp, 'Enter Security Gate PIN')
        self.assertNotContains(reprompt_resp, 'Spice Bazaar')

        stale_token_resp = fresh_safari_client.post(verify_url, {'gate_token': old_token})
        self.assertContains(stale_token_resp, 'Incorrect Security Gate PIN')

        # Entering new PIN authorizes again
        self.client.post(verify_url, {'pin': '5678'}, follow=True)
        reverified_resp = self.client.get(verify_url)
        self.assertContains(reverified_resp, 'AUTHORIZED SHOP VEHICLE')

    def test_verify_vehicle_displays_details_call_and_whatsapp_for_security(self):
        self.client.login(username='guard_one', password='password123')
        resp = self.client.get(reverse('verify_vehicle', args=[self.vehicle.qr_token]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'AUTHORIZED SHOP VEHICLE')
        self.assertContains(resp, 'KL-10-AB-1234')
        self.assertContains(resp, 'Spice Bazaar')
        self.assertContains(resp, 'Second')
        self.assertContains(resp, 'Arjun Nair')
        self.assertContains(resp, 'tel:+91 98765-43210')
        self.assertContains(resp, 'https://wa.me/919876543210')

        self.vehicle.is_active = False
        self.vehicle.save(update_fields=['is_active'])
        revoked_resp = self.client.get(reverse('verify_vehicle', args=[self.vehicle.qr_token]))
        self.assertEqual(revoked_resp.status_code, 200)
        self.assertContains(revoked_resp, 'INACTIVE / REVOKED')

    def test_security_dashboard_partial_plate_search_and_scanner(self):
        self.client.login(username='guard_one', password='password123')
        resp = self.client.get(reverse('security_dashboard'), {'q': '1234'})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'KL-10-AB-1234')
        self.assertContains(resp, reverse('verify_vehicle', args=[self.vehicle.qr_token]))
        self.assertContains(resp, 'html5-qrcode')

        resp_prefix = self.client.get(reverse('security_dashboard'), {'q': 'KL-10'})
        self.assertContains(resp_prefix, 'KL-10-AB-1234')

    def test_remember_me_session_persistence(self):
        self.client.post(
            reverse('login'),
            {'username': 'guard_one', 'password': 'password123', 'remember_me': 'on'},
        )
        self.assertEqual(self.client.session.get_expiry_age(), 60 * 60 * 24 * 30)
        self.client.post(reverse('logout'))

        self.client.post(
            reverse('login'),
            {'username': 'guard_one', 'password': 'password123'},
        )
        self.assertTrue(self.client.session.get_expire_at_browser_close())

    def test_manage_security_create_and_toggle_status(self):
        self.client.login(username='guard_one', password='password123')
        forbidden = self.client.get(reverse('manage_security'))
        self.assertEqual(forbidden.status_code, 403)
        self.client.post(reverse('logout'))

        self.client.login(username='admin_mgr', password='password123')
        create_resp = self.client.post(
            reverse('manage_security'),
            {
                'full_name': 'Vikram Singh',
                'username': 'guard_vikram',
                'phone_number': '+91 9876543210',
                'password': 'StrongGuardPassword!9',
            },
        )
        self.assertRedirects(create_resp, reverse('manage_security'))
        new_guard = User.objects.get(username='guard_vikram')
        self.assertEqual(new_guard.first_name, 'Vikram')
        self.assertEqual(new_guard.last_name, 'Singh')
        self.assertEqual(new_guard.profile.role, UserProfile.Role.SECURITY)
        self.assertEqual(new_guard.profile.phone_number, '+91 9876543210')
        self.assertTrue(new_guard.is_active)

        list_resp = self.client.get(reverse('manage_security'))
        self.assertContains(list_resp, '+91 9876543210')
        self.assertContains(list_resp, reverse('edit_security_guard', args=[new_guard.pk]))

        edit_keep_pw_resp = self.client.post(
            reverse('edit_security_guard', args=[new_guard.pk]),
            {
                'full_name': 'Vikram S. Nair',
                'username': 'guard_vikram_updated',
                'phone_number': '+91 9999988888',
                'new_password': '',
            },
        )
        self.assertRedirects(edit_keep_pw_resp, reverse('manage_security'))
        new_guard.refresh_from_db()
        new_guard.profile.refresh_from_db()
        self.assertEqual(new_guard.first_name, 'Vikram')
        self.assertEqual(new_guard.last_name, 'S. Nair')
        self.assertEqual(new_guard.username, 'guard_vikram_updated')
        self.assertEqual(new_guard.profile.phone_number, '+91 9999988888')
        self.assertTrue(new_guard.check_password('StrongGuardPassword!9'))

        edit_reset_pw_resp = self.client.post(
            reverse('edit_security_guard', args=[new_guard.pk]),
            {
                'full_name': 'Vikram S. Nair',
                'username': 'guard_vikram_updated',
                'phone_number': '+91 9999988888',
                'new_password': 'ResetGuardPassword!2',
            },
        )
        self.assertRedirects(edit_reset_pw_resp, reverse('manage_security'))
        new_guard.refresh_from_db()
        self.assertTrue(new_guard.check_password('ResetGuardPassword!2'))

        toggle_resp = self.client.post(
            reverse('toggle_security_status', args=[new_guard.pk])
        )
        self.assertRedirects(toggle_resp, reverse('manage_security'))
        new_guard.refresh_from_db()
        self.assertFalse(new_guard.is_active)

        toggle_back_resp = self.client.post(
            reverse('toggle_security_status', args=[new_guard.pk])
        )
        self.assertRedirects(toggle_back_resp, reverse('manage_security'))
        new_guard.refresh_from_db()
        self.assertTrue(new_guard.is_active)


class PolishAndScanLogTests(TestCase):
    def setUp(self):
        self.temp_media = tempfile.mkdtemp()
        self.admin_user = User.objects.create_superuser(
            username='polish_admin',
            email='padmin@mall.com',
            password='password123',
        )
        self.guard_user = User.objects.create_user(
            username='polish_guard',
            first_name='Meera',
            last_name='Rao',
            password='password123',
        )
        with override_settings(MEDIA_ROOT=self.temp_media):
            self.shop = Shop.objects.create(
                shop_name='Tech Hub',
                floor='Third',
                owner_name='Rohan Das',
                phone_number='9988776655',
            )
            self.vehicle = Vehicle.objects.create(
                shop=self.shop,
                vehicle_number='KA-01-XY-7777',
                vehicle_type=Vehicle.VehicleType.SUV,
            )

    def tearDown(self):
        shutil.rmtree(self.temp_media, ignore_errors=True)

    def test_root_url_redirects_by_auth_and_role(self):
        anon_resp = self.client.get(reverse('home'))
        self.assertRedirects(anon_resp, reverse('login'))

        self.client.login(username='polish_guard', password='password123')
        sec_resp = self.client.get(reverse('home'))
        self.assertRedirects(sec_resp, reverse('security_dashboard'))
        self.client.post(reverse('logout'))

        self.client.login(username='polish_admin', password='password123')
        adm_resp = self.client.get(reverse('home'))
        self.assertRedirects(adm_resp, reverse('admin_dashboard'))

    def test_scan_log_recorded_and_shown_on_admin_dashboard(self):
        self.assertIn(ScanLog, admin.site._registry)

        self.client.login(username='polish_guard', password='password123')
        self.client.get(reverse('verify_vehicle', args=[self.vehicle.qr_token]))
        self.assertEqual(ScanLog.objects.count(), 1)
        log = ScanLog.objects.first()
        self.assertEqual(log.vehicle, self.vehicle)
        self.assertEqual(log.scanned_by, self.guard_user)
        self.client.post(reverse('logout'))

        self.client.login(username='polish_admin', password='password123')
        dash_resp = self.client.get(reverse('admin_dashboard'))
        self.assertContains(dash_resp, 'Recent Scans')
        self.assertContains(dash_resp, 'KA-01-XY-7777')
        self.assertContains(dash_resp, 'Meera Rao')

    @override_settings(DEBUG=False, ALLOWED_HOSTS=['testserver'])
    def test_custom_403_and_404_templates(self):
        not_found = self.client.get('/non-existent-route/')
        self.assertEqual(not_found.status_code, 404)
        self.assertContains(not_found, 'Page Not Found', status_code=404)

        self.client.login(username='polish_guard', password='password123')
        forbidden = self.client.get(reverse('admin_dashboard'))
        self.assertEqual(forbidden.status_code, 403)
        self.assertContains(
            forbidden,
            'Access Denied: Authorized Mall Security Personnel Only',
            status_code=403,
        )

    def test_ensure_default_admin_command_is_idempotent(self):
        call_command('ensure_default_admin')
        call_command('ensure_default_admin')
        default_admin = User.objects.get(username='spacemall')
        self.assertTrue(default_admin.is_superuser)
        self.assertTrue(default_admin.check_password('spacemall123'))
        self.assertEqual(default_admin.profile.role, UserProfile.Role.ADMIN)

    def test_qr_code_encodes_full_live_pythonanywhere_url(self):
        with override_settings(MEDIA_ROOT=self.temp_media):
            with patch('parking.utils.qrcode.QRCode.add_data') as mock_add_data:
                generate_vehicle_qr_sticker(self.vehicle)
                expected_url = (
                    f'https://mikhilab.pythonanywhere.com/verify/{self.vehicle.qr_token}/'
                )
                mock_add_data.assert_called_once_with(expected_url)


class BrandingAndProductionConfigTests(TestCase):
    def test_default_mall_name_in_login_and_navbar(self):
        resp = self.client.get(reverse('login'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Space Mall')

    @override_settings(MALL_NAME='Emerald Plaza')
    def test_custom_mall_name_propagates_to_templates(self):
        resp = self.client.get(reverse('login'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Emerald Plaza')
        self.assertNotContains(resp, 'Space Mall')

    def test_whitenoise_and_static_root_configured(self):
        self.assertEqual(settings.STATIC_ROOT, settings.BASE_DIR / 'staticfiles')
        self.assertIn(
            'whitenoise.middleware.WhiteNoiseMiddleware',
            settings.MIDDLEWARE,
        )
