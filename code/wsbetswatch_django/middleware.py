"""
Middleware for handling user timezone preferences.

This middleware activates the user's timezone from the session
for all Django operations in the current request.
"""
from django.utils import timezone
from zoneinfo import ZoneInfo


class TimezoneMiddleware:
    """
    Middleware to activate user timezone from session.

    Reads the user's timezone from session storage and activates it
    for the current request. This ensures all datetime operations
    use the user's local timezone.
    """

    def __init__(self, get_response):
        """
        Initialize middleware.

        Args:
            get_response: The next middleware or view in the chain
        """
        self.get_response = get_response

    def __call__(self, request):
        """
        Process request and activate user timezone.

        Args:
            request: HTTP request object

        Returns:
            HTTP response from next middleware/view
        """
        # Get timezone from session (default to UTC if not set)
        tzname = request.session.get('django_timezone', 'UTC')

        try:
            # Activate the user's timezone for this request
            timezone.activate(ZoneInfo(tzname))
        except Exception:
            # If invalid timezone, fall back to UTC
            timezone.activate(ZoneInfo('UTC'))

        response = self.get_response(request)

        # Deactivate timezone after request
        timezone.deactivate()

        return response
