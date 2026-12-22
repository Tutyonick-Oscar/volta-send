from rest_framework import status as http_status
from rest_framework.response import Response

from voltasend.apps.core import codes

ENVELOPE_KEYS = ("success", "response_code", "response_data", "response_message")


def build_envelope(*, success: bool = True, data=None, message: str = "", code: str | None = None) -> dict:
    return {
        "success": success,
        "response_code": code or (codes.API_SUCCESS if success else codes.API_GENERIC_ERROR),
        "response_data": data,
        "response_message": message,
    }


def is_envelope(data) -> bool:
    return isinstance(data, dict) and all(key in data for key in ENVELOPE_KEYS)


def api_response(
    *,
    success: bool = True,
    data=None,
    message: str = "",
    code: str | None = None,
    status: int | None = None,
) -> Response:
    """
    Standard API envelope: {success, response_code, response_data, response_message}.
    `code` and `status` default from `success`.
    """
    return Response(
        build_envelope(success=success, data=data, message=message, code=code),
        status=status or (http_status.HTTP_200_OK if success else http_status.HTTP_400_BAD_REQUEST),
    )
