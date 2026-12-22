from django.core.exceptions import PermissionDenied
from django.http import Http404
from rest_framework import exceptions
from rest_framework.views import exception_handler

from voltasend.api.responses import build_envelope
from voltasend.apps.core import codes

# Order matters: the first matching class wins (subclasses before parents).
EXCEPTION_CODES = (
    (exceptions.ValidationError, codes.API_VALIDATION_ERROR),
    (exceptions.NotAuthenticated, codes.API_NOT_AUTHENTICATED),
    (exceptions.AuthenticationFailed, codes.API_NOT_AUTHENTICATED),  # includes simplejwt InvalidToken
    (exceptions.PermissionDenied, codes.API_PERMISSION_DENIED),
    (exceptions.NotFound, codes.API_OBJECT_NOT_FOUND),
    (exceptions.Throttled, codes.API_THROTTLED),
)


def get_error_code(exc) -> str:
    for exc_class, code in EXCEPTION_CODES:
        if isinstance(exc, exc_class):
            return code
    return codes.API_GENERIC_ERROR


def api_exception_handler(exc, context):
    """
    Wraps every DRF error in the standard envelope (success=false).
    The Response object is kept to preserve headers (WWW-Authenticate, Retry-After).
    """
    response = exception_handler(exc, context)
    if response is None:
        return None  # unhandled -> 500

    # DRF converts Django's Http404 / PermissionDenied internally
    if isinstance(exc, Http404):
        exc = exceptions.NotFound()
    elif isinstance(exc, PermissionDenied):
        exc = exceptions.PermissionDenied()

    data = response.data
    if isinstance(data, dict) and set(data) <= {"detail", "code", "messages"} and "detail" in data:
        # single message errors ({"detail": ...}, simplejwt adds code/messages)
        message = str(data["detail"])
        details = {k: v for k, v in data.items() if k != "detail"} or None
    elif isinstance(data, list):
        message = " ".join(str(item) for item in data)
        details = data
    else:
        message = "Invalid data"
        details = data

    response.data = build_envelope(success=False, data=details, message=message, code=get_error_code(exc))
    return response
