"""
Project-wide views for wsbetswatch_django.

Contains utility views that are not specific to any particular app.
"""
import json
from django.http import JsonResponse
from django.views.decorators.http import require_POST
from django.views.decorators.csrf import csrf_exempt
from zoneinfo import ZoneInfo


@require_POST
def set_timezone(request):
    """
    AJAX endpoint to store user timezone in session.

    Receives the user's browser timezone and stores it in the session
    for use by TimezoneMiddleware.

    Args:
        request: HTTP POST request with JSON body containing 'timezone'

    Returns:
        JsonResponse with success status

    Raises:
        ValueError: If timezone is invalid
    """
    try:
        data = json.loads(request.body)
        timezone = data.get('timezone', 'UTC')

        # Validate timezone
        try:
            ZoneInfo(timezone)
        except Exception:
            timezone = 'UTC'

        # Store in session
        request.session['django_timezone'] = timezone

        return JsonResponse({'status': 'success', 'timezone': timezone})

    except Exception as e:
        return JsonResponse({'status': 'error', 'message': str(e)}, status=400)
