"""
Dependency-free readiness endpoint, as swxtrader's.

``GET /healthz/`` proves that the Django WSGI application loaded and can
dispatch a request, nothing more. It must not touch the database, the
filesystem or the outbound network: readiness here is "the web process
serves", not "every downstream dependency is healthy". The deploy scripts
probe it after restarting Gunicorn.
"""

from django.http import HttpResponse


def healthz(request):
    """
    Answer the readiness probe.

    Args:
        request: HTTP request object

    Returns:
        HttpResponse with exactly {"status":"ok"} as JSON
    """
    return HttpResponse('{"status":"ok"}', content_type="application/json")
