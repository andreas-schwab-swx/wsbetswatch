"""
URL configuration for wsbetswatch_django project.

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
from reddit.admin import database_stats_view
from reddit.views import heatmap_view
from .health import healthz
from .views import set_timezone


# Add custom admin URLs
admin_patterns = [
    path('database-stats/', database_stats_view, name='database_stats'),
]

urlpatterns = [
    path('healthz/', healthz, name='healthz'),
    path('', heatmap_view, name='home'),
    path('set-timezone/', set_timezone, name='set_timezone'),
    path('admin/', include(admin_patterns)),
    path('admin/', admin.site.urls),
]
