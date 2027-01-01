"""
Dedicated Authentication, 2FA/OTP, Session, Token, CSRF, Cookie & Rate-Limit QA Suite.
- Strictly uses dedicated synthetic test accounts in isolated in-memory SQLite (`settings_test`).
- Never touches real admins, real passwords, or production `neondb`.
"""

from datetime import timedelta

from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import AccessToken

from .crm_permissions import CRM_GROUP_ADMIN
from .models import Admin2FA, AuditLog
from .two_factor import generate_base32_secret, get_totp_token


class AuthSecurityAndSessionQATests(APITestCase):
    def setUp(self):
        cache.clear()
        self.admin_pw = 'SynthAuth!2027-TestOnly'
        self.admin = User.objects.create_user(
            username='qa_auth_admin',
            email='qa_auth_admin@example.test',
            password=self.admin_pw,
            is_staff=True,
        )
        grp, _ = Group.objects.get_or_create(name=CRM_GROUP_ADMIN)
        self.admin.groups.add(grp)

        self.inactive = User.objects.create_user(
            username='qa_inactive',
            email='qa_inactive@example.test',
            password=self.admin_pw,
            is_staff=True,
            is_active=False,
        )
        self.nonstaff = User.objects.create_user(
            username='qa_nonstaff',
            email='qa_nonstaff@example.test',
            password=self.admin_pw,
            is_staff=False,
        )

    def test_valid_invalid_empty_malformed_inactive_and_nonstaff_login(self):
        # Empty fields -> 400
        self.assertEqual(self.client.post('/api/auth/login/', {}, format='json').status_code, 400)
        self.assertEqual(self.client.post('/api/auth/login/', {'username': 'qa_auth_admin', 'password': ''}, format='json').status_code, 400)

        # Malformed oversized input -> 400
        self.assertEqual(self.client.post('/api/auth/login/', {'username': 'x' * 300, 'password': 'pw'}, format='json').status_code, 400)
        self.assertEqual(self.client.post('/api/auth/login/', {'username': 'qa_auth_admin', 'password': 'p' * 5000}, format='json').status_code, 400)

        # Wrong password -> 401 (no secret leaked in response)
        bad = self.client.post('/api/auth/login/', {'username': 'qa_auth_admin', 'password': 'WrongPassword!'}, format='json')
        self.assertEqual(bad.status_code, 401)
        self.assertNotIn('WrongPassword', str(bad.data))

        # Reset throttle bucket so inactive/non-staff/valid paths test auth logic (rate limiting has dedicated test)
        cache.clear()
        # Inactive staff -> 401
        inact = self.client.post('/api/auth/login/', {'username': 'qa_inactive', 'password': self.admin_pw}, format='json')
        self.assertEqual(inact.status_code, 401)

        # Non-staff -> 401 (generic message prevents account enumeration)
        ns = self.client.post('/api/auth/login/', {'username': 'qa_nonstaff', 'password': self.admin_pw}, format='json')
        self.assertEqual(ns.status_code, 401)
        self.assertEqual(ns.data.get('detail'), bad.data.get('detail'))

        # Valid login by username & email -> 200 with access + refresh JWT
        ok = self.client.post('/api/auth/login/', {'username': 'qa_auth_admin', 'password': self.admin_pw}, format='json')
        self.assertEqual(ok.status_code, 200)
        self.assertIn('access', ok.data)
        self.assertIn('refresh', ok.data)
        self.assertNotIn('password', str(ok.data).lower())

        # Refresh token works
        ref = self.client.post('/api/auth/token/refresh/', {'refresh': ok.data['refresh']}, format='json')
        self.assertEqual(ref.status_code, 200)
        self.assertIn('access', ref.data)

        # Invalid/expired access token rejected on protected URLs
        self.client.credentials(HTTP_AUTHORIZATION='Bearer invalid.jwt.token')
        self.assertEqual(self.client.get('/api/crm/me/').status_code, 401)
        self.assertEqual(self.client.get('/api/inquiries/').status_code, 401)

        # Logged out (no auth header) rejected on protected URLs
        self.client.credentials()
        self.assertEqual(self.client.get('/api/crm/me/').status_code, 401)
        self.assertEqual(self.client.get('/api/admin/stats/').status_code, 401)
        self.assertEqual(self.client.get('/api/crm/outreach/prospects/').status_code, 401)

    def test_2fa_pending_token_cannot_bypass_2fa_or_mint_after_deactivation(self):
        secret = generate_base32_secret()
        Admin2FA.objects.create(user=self.admin, secret_key=secret, is_enabled=True, backup_codes=[])

        # Step 1: password login yields temp_token with 2fa_pending=True
        step1 = self.client.post('/api/auth/login/', {'username': 'qa_auth_admin', 'password': self.admin_pw}, format='json')
        self.assertEqual(step1.status_code, 200)
        self.assertTrue(step1.data['requires_2fa'])
        temp_token = step1.data['temp_token']
        self.assertNotIn('access', step1.data)

        # Temp token MUST expire quickly (<= 6 min, NOT 60 min!)
        parsed = AccessToken(temp_token)
        remaining = parsed['exp'] - parsed['iat']
        self.assertLessEqual(remaining, 360)

        # CRITICAL REGRESSION: temp_token MUST NOT authenticate protected APIs!
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {temp_token}')
        self.assertEqual(self.client.get('/api/crm/me/').status_code, 401)
        self.assertEqual(self.client.get('/api/inquiries/').status_code, 401)
        self.assertEqual(self.client.get('/api/crm/outreach/prospects/').status_code, 401)
        self.client.credentials()

        # Bad OTP code -> 401
        bad_otp = self.client.post('/api/auth/2fa/verify/', {'temp_token': temp_token, 'code': '000000'}, format='json')
        self.assertEqual(bad_otp.status_code, 401)

        # Deactivated user after Step 1 MUST NOT pass Step 2!
        valid_code = get_totp_token(secret)
        self.admin.is_active = False
        self.admin.save(update_fields=['is_active'])
        deact = self.client.post('/api/auth/2fa/verify/', {'temp_token': temp_token, 'code': valid_code}, format='json')
        self.assertEqual(deact.status_code, 401)

        # Re-enable user -> valid TOTP succeeds & grants full access token
        self.admin.is_active = True
        self.admin.save(update_fields=['is_active'])
        ok2 = self.client.post('/api/auth/2fa/verify/', {'temp_token': temp_token, 'code': valid_code}, format='json')
        self.assertEqual(ok2.status_code, 200)
        self.assertIn('access', ok2.data)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {ok2.data['access']}")
        self.assertEqual(self.client.get('/api/crm/me/').status_code, 200)

        # Full access token MUST NOT be accepted as a 2FA temp_token
        cache.clear()
        replay = self.client.post('/api/auth/2fa/verify/', {'temp_token': ok2.data['access'], 'code': valid_code}, format='json')
        self.assertEqual(replay.status_code, 401)

    def test_2fa_verify_is_throttled_and_login_rate_limited(self):
        from .views import CustomAuthLoginView, TwoFactorVerifyView
        self.assertEqual(CustomAuthLoginView.throttle_scope, 'auth_login')
        self.assertEqual(TwoFactorVerifyView.throttle_scope, 'auth_login')

        # 6 rapid login attempts trigger 429 (auth_login=5/min)
        codes = []
        for _ in range(6):
            r = self.client.post('/api/auth/login/', {'username': 'qa_auth_admin', 'password': 'bad'}, format='json')
            codes.append(r.status_code)
        self.assertIn(429, codes)

    def test_no_secret_leak_in_audit_logs_and_cookie_security_defaults(self):
        from django.conf import settings
        self.client.post('/api/auth/login/', {'username': 'qa_auth_admin', 'password': self.admin_pw}, format='json')
        all_logs = ' '.join(AuditLog.objects.values_list('details', flat=True))
        self.assertNotIn(self.admin_pw, all_logs)
        self.assertTrue(settings.SESSION_COOKIE_HTTPONLY)
        self.assertTrue(settings.CSRF_COOKIE_HTTPONLY)
        self.assertEqual(settings.SESSION_COOKIE_SAMESITE, 'Lax')
        self.assertEqual(settings.CSRF_COOKIE_SAMESITE, 'Lax')
