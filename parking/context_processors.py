from django.conf import settings


def mall_branding(request):
    """Inject dynamic mall branding into all template contexts."""
    return {
        'MALL_NAME': getattr(settings, 'MALL_NAME', 'Space Mall'),
    }
