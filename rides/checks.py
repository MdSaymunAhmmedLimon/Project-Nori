from django.conf import settings
from django.core.checks import Warning, register


@register(deploy=True)
def deployment_checks(app_configs, **kwargs):
    if not settings.REDIS_URL:
        return [Warning("Set REDIS_URL for shared live updates and rate limiting across processes.", id="rides.W001")]
    return []
