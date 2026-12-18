# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

# Python imports
import base64
import hashlib
import hmac
import json
import time

# Django imports
from django.conf import settings
from django.db.models import Q
from django.utils import timezone

# Third party imports
from rest_framework import authentication
from rest_framework.exceptions import AuthenticationFailed

# Module imports
from plane.db.models import APIToken, User

MAX_ACTING_TOKEN_PREFIX = "max_act."
MAX_ACTING_TOKEN_MAX_TTL = 600


class APIKeyAuthentication(authentication.BaseAuthentication):
    """
    Authentication with an API Key (or a short-lived HMAC-signed per-user
    acting-as token issued by the trusted Max Teams bot Lambda).
    """

    www_authenticate_realm = "api"
    media_type = "application/json"
    auth_header_name = "X-Api-Key"

    def get_api_token(self, request):
        return request.headers.get(self.auth_header_name)

    def _validate_max_acting_token(self, token: str):
        service_secret = (getattr(settings, "MAX_BOT_SERVICE_TOKEN", "") or "").strip()
        if not service_secret:
            raise AuthenticationFailed("Max bot service authentication is not configured")

        parts = token.split(".")
        if len(parts) != 3 or parts[0] != "max_act":
            raise AuthenticationFailed("Malformed acting token")

        _, payload_b64, sig_hex = parts
        expected_sig = hmac.new(
            service_secret.encode("utf-8"),
            payload_b64.encode("ascii"),
            hashlib.sha256,
        ).hexdigest()
        if not hmac.compare_digest(expected_sig, sig_hex):
            raise AuthenticationFailed("Invalid acting token signature")

        try:
            padded = payload_b64 + "=" * (-len(payload_b64) % 4)
            payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        except Exception as exc:
            raise AuthenticationFailed("Unreadable acting token payload") from exc

        email = str(payload.get("email") or "").strip().lower()
        exp = float(payload.get("exp") or 0)
        now = time.time()
        if not email or exp < now or exp > now + MAX_ACTING_TOKEN_MAX_TTL + 60:
            raise AuthenticationFailed("Acting token expired or invalid")

        user = User.objects.filter(email__iexact=email, is_active=True).first()
        if not user and email.endswith("@osius.com"):
            alt_email = email[:-len("@osius.com")] + "@osidigital.com"
            user = User.objects.filter(email__iexact=alt_email, is_active=True).first()
        if not user:
            raise AuthenticationFailed(f"No active Osiris account found for {email}")

        return (user, token)

    def validate_api_token(self, token):
        if isinstance(token, str) and token.startswith(MAX_ACTING_TOKEN_PREFIX):
            return self._validate_max_acting_token(token)

        try:
            api_token = APIToken.objects.get(
                Q(Q(expired_at__gt=timezone.now()) | Q(expired_at__isnull=True)),
                token=token,
                is_active=True,
                user__is_active=True,
            )
        except APIToken.DoesNotExist:
            raise AuthenticationFailed("Given API token is not valid")

        # save api token last used
        api_token.last_used = timezone.now()
        api_token.save(update_fields=["last_used"])
        return (api_token.user, api_token.token)

    def authenticate(self, request):
        token = self.get_api_token(request=request)
        if not token:
            return None

        # Validate the API token
        user, token = self.validate_api_token(token)
        return user, token
