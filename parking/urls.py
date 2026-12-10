from django.urls import path

from . import views

urlpatterns = [
    path('', views.home_view, name='home'),
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('dashboard/', views.admin_dashboard, name='admin_dashboard'),
    path('shops/register/', views.register_shop, name='register_shop'),
    path('shops/<int:shop_id>/add-vehicle/', views.add_vehicle, name='add_vehicle'),
    path('vehicles/<int:vehicle_id>/qr/', views.qr_preview, name='qr_preview'),
    path('vehicles/<int:vehicle_id>/edit/', views.edit_vehicle, name='edit_vehicle'),
    path('vehicles/<int:vehicle_id>/delete/', views.delete_vehicle, name='delete_vehicle'),
    path('security/', views.security_dashboard, name='security_dashboard'),
    path('security/manage/', views.manage_security, name='manage_security'),
    path('security/pin/update/', views.update_gate_pin, name='update_gate_pin'),
    path(
        'security/manage/<int:user_id>/edit/',
        views.edit_security_guard,
        name='edit_security_guard',
    ),
    path(
        'security/manage/<int:user_id>/toggle/',
        views.toggle_security_status,
        name='toggle_security_status',
    ),
    path('verify/<uuid:qr_token>/', views.verify_vehicle, name='verify_vehicle'),
]
