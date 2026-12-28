from rest_framework.exceptions import ValidationError
from rest_framework.views import exception_handler


def handle_exception(error, context):
    """Give every error the same form: {"error": {"code", "message", "fields"}}."""
    response = exception_handler(error, context)
    if response is None:
        return None
    if isinstance(error, ValidationError):
        body = {
            "code": "invalid",
            "message": "The request has invalid parameters.",
            "fields": response.data,
        }
    else:
        detail = response.data["detail"]
        body = {"code": detail.code, "message": str(detail), "fields": {}}
    response.data = {"error": body}
    return response
