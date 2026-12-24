# Reads a Bearer token and makes the verified caller’s claims available to HTTP views and gRPC handlers.

from functools import wraps

from django.http import JsonResponse

from tracker.jwt_verifier import (
    SigningKeysUnavailable,
    TokenVerificationError,
    verify_access_token,
)


def _unauthorized(message):
    response = JsonResponse({"error": message}, status=401)
    response.headers["WWW-Authenticate"] = "Bearer"
    return response


def authenticate_bearer(authorization):
    parts = authorization.split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise TokenVerificationError("A Bearer access token is required.")
    return verify_access_token(parts[1])


# The decorator runs before the HTTP view and attaches the verified claims to the request.
def require_authentication(view):
    @wraps(view)
    def authenticated_view(request, *args, **kwargs):
        authorization = request.headers.get("Authorization", "").split()
        if len(authorization) != 2 or authorization[0].lower() != "bearer":
            return _unauthorized("A Bearer access token is required.")

        try:
            request.auth_claims = authenticate_bearer(request.headers.get("Authorization", ""))
        # A key service outage is different from a rejected credential.
        except SigningKeysUnavailable:
            return JsonResponse({"error": "Identity verification is temporarily unavailable."}, status=503)
        except TokenVerificationError:
            return _unauthorized("Invalid or expired access token.")

        if "mcp_scopes" in request.auth_claims:
            return JsonResponse({"error": "Use the MCP endpoint for scoped tokens."}, status=403)
        return view(request, *args, **kwargs)

    return authenticated_view
