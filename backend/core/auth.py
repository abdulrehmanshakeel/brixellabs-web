"""
Hardened JWT authentication class for BrixelLabs.
Blocks temporary pre-2FA tokens (`2fa_pending=True`) from authenticating ANY
protected API endpoint before completing the TOTP / backup-code challenge.
"""

from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import AuthenticationFailed


class SafeJWTAuthentication(JWTAuthentication):
    def get_user(self, validated_token):
        if validated_token.get('2fa_pending') is True:
            raise AuthenticationFailed(
                'Two-factor authentication verification is required before accessing this resource.',
                code='two_factor_required',
            )
        return super().get_user(validated_token)

