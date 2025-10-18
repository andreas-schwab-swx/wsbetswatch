"""
URL configuration for django_wsbets project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path, include
from django.http import HttpResponse
from reddit.admin import database_stats_view


def home_view(request):
    """
    Simple home view.

    Args:
        request: HTTP request object

    Returns:
        HTTP response with simple text
    """
    return HttpResponse("WSBetsWatCH")


# Add custom admin URLs
admin_patterns = [
    path('database-stats/', database_stats_view, name='database_stats'),
]

urlpatterns = [
    path('', home_view, name='home'),
    path('admin/', include(admin_patterns)),
    path('admin/', admin.site.urls),
]
