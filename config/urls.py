from django.conf import settings
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.static import serve
from django.contrib.staticfiles.urls import staticfiles_urlpatterns



admin.site.site_title = "VOLTA"
admin.site.site_header = "VOLTA ADMIN"
admin.site.index_title = "VOLTA ADMIN"

urlpatterns = [
    path('voltage/', admin.site.urls),
]
if settings.DEBUG:
    # media files (dev only)
    urlpatterns += [
        re_path(rf"^{settings.MEDIA_URL.lstrip('/')}(?P<path>.*)$", serve, {"document_root": settings.MEDIA_ROOT}),
    ]
if settings.DEBUG:
    # Static file serving when using Gunicorn + Uvicorn for local web socket development
    urlpatterns += staticfiles_urlpatterns()

urlpatterns += [
    # API base url
    path("api/v1/", include("config.api_router")),
]