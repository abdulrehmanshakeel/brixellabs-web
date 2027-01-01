"""
Tests for Outreach Email Accounts Settings API:
- Provider inspection & masked env status (zero secret leakage)
- Secret-key blocking (password/api_key/client_secret/token -> 400)
- Account metadata update & domain auth validation
- Non-sending Test Connection (email_sent=False)
- Disconnect & truthful Token Refresh (never fakes OAuth refresh)
- RBAC (CRM Admin only; Sales/Viewer/Delivery/anon blocked)
"""

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from rest_framework import status
from rest_framework.test import APITestCase

from core.crm_permissions import (
    CRM_GROUP_ADMIN,
    CRM_GROUP_DELIVERY,
    CRM_GROUP_SALES,
    CRM_GROUP_VIEWER,
)

User = get_user_model()


class OutreachEmailAccountsAPITests(APITestCase):
    def setUp(self):
        self.admin_u = self._make_staff('ea_admin', CRM_GROUP_ADMIN)
        self.sales_u = self._make_staff('ea_sales', CRM_GROUP_SALES)
        self.viewer_u = self._make_staff('ea_viewer', CRM_GROUP_VIEWER)
        self.delivery_u = self._make_staff('ea_delivery', CRM_GROUP_DELIVERY)

    def _make_staff(self, username, group_name):
        grp, _ = Group.objects.get_or_create(name=group_name)
        u = User.objects.create_user(
            username=username, email=f'{username}@example.test', password='TestOnly-Pass-2026!', is_staff=True
        )
        u.groups.add(grp)
        return u

    def test_rbac_admin_only(self):
        self.assertIn(
            self.client.get('/api/crm/outreach/email-accounts/').status_code,
            (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN),
        )
        for u in (self.sales_u, self.viewer_u, self.delivery_u):
            self.client.force_authenticate(user=u)
            self.assertEqual(self.client.get('/api/crm/outreach/email-accounts/').status_code, status.HTTP_403_FORBIDDEN)
            self.assertEqual(self.client.post('/api/crm/outreach/email-accounts/test-connection/').status_code, status.HTTP_403_FORBIDDEN)

    def test_get_supported_providers_update_and_secret_rejection(self):
        self.client.force_authenticate(user=self.admin_u)
        gr = self.client.get('/api/crm/outreach/email-accounts/')
        self.assertEqual(gr.status_code, status.HTTP_200_OK)
        self.assertTrue(gr.data['environment']['credentials_masked'])
        self.assertTrue(gr.data['requires_user_approval_before_live_send'])
        prov_ids = {p['id'] for p in gr.data['supported_providers']}
        self.assertEqual(prov_ids, {'resend', 'brevo', 'google_oauth', 'microsoft_graph', 'smtp'})

        # Reject secrets in DB payload
        for bad_payload in (
            {'api_key': 're_secret_123'},
            {'client_secret': 'xyz'},
            {'app_password': 'pw'},
            {'refresh_token': 'tok'},
        ):
            r = self.client.patch('/api/crm/outreach/email-accounts/', bad_payload, format='json')
            self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)

        # Save non-secret profile cleanly
        upd = self.client.put('/api/crm/outreach/email-accounts/', {
            'account_label': 'BrixelLabs Mail',
            'provider': 'resend',
            'sender_name': 'BrixelLabs Studio',
            'sender_email': 'hello@mail.brixellabs.com',
            'reply_to_email': 'brixellabs@gmail.com',
            'signature_text': 'Best,\nBrixelLabs',
            'sandbox_mode': True,
            'outgoing_enabled': False,
            'incoming_enabled': False,
            'domain_auth': {'domain': 'mail.brixellabs.com', 'spf': 'configured_externally', 'dkim': 'not_checked', 'dmarc': 'not_checked'},
        }, format='json')
        self.assertEqual(upd.status_code, status.HTTP_200_OK)
        self.assertEqual(upd.data['account']['sender_email'], 'hello@mail.brixellabs.com')
        self.assertEqual(upd.data['account']['domain_auth']['spf'], 'configured_externally')

    def test_test_connection_disconnect_and_refresh_truthful(self):
        self.client.force_authenticate(user=self.admin_u)
        # Non-sending test
        tr = self.client.post('/api/crm/outreach/email-accounts/test-connection/')
        self.assertEqual(tr.status_code, status.HTTP_200_OK)
        self.assertFalse(tr.data['email_sent'])

        # Disconnect
        dr = self.client.post('/api/crm/outreach/email-accounts/disconnect/')
        self.assertEqual(dr.status_code, status.HTTP_200_OK)
        self.assertTrue(dr.data['disconnected'])
        self.assertEqual(dr.data['account']['connection_status'], 'disconnected')

        # Refresh token truthfully reports OAuth not configured
        rr = self.client.post('/api/crm/outreach/email-accounts/refresh-token/')
        self.assertEqual(rr.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(rr.data['refreshed'])
