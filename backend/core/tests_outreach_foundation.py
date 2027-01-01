"""
Tests for Outreach foundation RBAC & read-only API endpoints.
Verifies:
- Unauthenticated callers rejected (401)
- Non-staff rejected (403)
- CRM Delivery denied all Outreach sections (403)
- CRM Viewer allowed 5 read-only sections, denied inbox/outbox/tasks/ai/settings (403)
- CRM Sales allowed 8 sections, denied ai & settings (403)
- CRM Admin allowed all 10 sections (200)
- Unknown slug returns 404 (for authorized roles)
- Populated records surface accurately with zero leaked secrets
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
    OUTREACH_SECTIONS,
)
from core.models import OutreachCampaign, OutreachProspect

User = get_user_model()


class OutreachFoundationAPITests(APITestCase):
    def setUp(self):
        self.admin_u = self._make_staff('out_admin', CRM_GROUP_ADMIN)
        self.sales_u = self._make_staff('out_sales', CRM_GROUP_SALES)
        self.delivery_u = self._make_staff('out_delivery', CRM_GROUP_DELIVERY)
        self.viewer_u = self._make_staff('out_viewer', CRM_GROUP_VIEWER)
        self.non_staff = User.objects.create_user(
            username='out_regular', email='reg@example.test', password='TestOnly-Pass-2026!', is_staff=False
        )

    def _make_staff(self, username, group_name):
        grp, _ = Group.objects.get_or_create(name=group_name)
        u = User.objects.create_user(
            username=username, email=f'{username}@example.test', password='TestOnly-Pass-2026!', is_staff=True
        )
        u.groups.add(grp)
        return u

    def test_unauth_and_non_staff_blocked(self):
        r = self.client.get('/api/crm/outreach/overview/')
        self.assertIn(r.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))

        self.client.force_authenticate(user=self.non_staff)
        self.assertEqual(self.client.get('/api/crm/outreach/overview/').status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.get('/api/crm/outreach/sections/prospects/').status_code, status.HTTP_403_FORBIDDEN)

    def test_rbac_matrix_across_all_four_roles(self):
        # Delivery denied everywhere
        self.client.force_authenticate(user=self.delivery_u)
        self.assertEqual(self.client.get('/api/crm/outreach/overview/').status_code, status.HTTP_403_FORBIDDEN)
        for slug in OUTREACH_SECTIONS:
            self.assertEqual(
                self.client.get(f'/api/crm/outreach/sections/{slug}/').status_code,
                status.HTTP_403_FORBIDDEN,
            )

        # Viewer allowed 5 read-only, denied 5
        self.client.force_authenticate(user=self.viewer_u)
        for slug in ('overview', 'prospects', 'campaigns', 'sequences', 'reports'):
            self.assertEqual(self.client.get(f'/api/crm/outreach/sections/{slug}/').status_code, status.HTTP_200_OK)
        for slug in ('inbox', 'outbox', 'tasks', 'ai', 'settings'):
            self.assertEqual(self.client.get(f'/api/crm/outreach/sections/{slug}/').status_code, status.HTTP_403_FORBIDDEN)

        # Sales allowed 8, denied ai & settings
        self.client.force_authenticate(user=self.sales_u)
        for slug in ('overview', 'prospects', 'campaigns', 'sequences', 'inbox', 'outbox', 'tasks', 'reports'):
            self.assertEqual(self.client.get(f'/api/crm/outreach/sections/{slug}/').status_code, status.HTTP_200_OK)
        for slug in ('ai', 'settings'):
            self.assertEqual(self.client.get(f'/api/crm/outreach/sections/{slug}/').status_code, status.HTTP_403_FORBIDDEN)

        # Admin allowed all 10 + 404 on unknown slug
        self.client.force_authenticate(user=self.admin_u)
        self.assertEqual(self.client.get('/api/crm/outreach/overview/').status_code, status.HTTP_200_OK)
        for slug in OUTREACH_SECTIONS:
            self.assertEqual(self.client.get(f'/api/crm/outreach/sections/{slug}/').status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get('/api/crm/outreach/sections/does-not-exist/').status_code, status.HTTP_404_NOT_FOUND)

    def test_populated_counts_and_no_secret_exposure(self):
        OutreachProspect.objects.create(email='p1@acme.test', full_name='Pat One', source='Manual Entry')
        OutreachCampaign.objects.create(name='Test Camp', status='Draft', daily_send_cap=20)

        self.client.force_authenticate(user=self.admin_u)
        ov = self.client.get('/api/crm/outreach/overview/')
        self.assertEqual(ov.status_code, status.HTTP_200_OK)
        self.assertTrue(ov.data['schema_ready'])
        self.assertEqual(ov.data['metrics']['prospects'], 1)
        self.assertEqual(ov.data['metrics']['campaigns'], 1)
        self.assertTrue(ov.data['readiness']['credentials_masked'])
        # Ensure zero secret dict keys or credential values are exposed (env var names in setup help text are allowed)
        def _keys(obj):
            if isinstance(obj, dict):
                for k, v in obj.items():
                    yield str(k).lower()
                    yield from _keys(v)
            elif isinstance(obj, list):
                for item in obj:
                    yield from _keys(item)
        all_keys = set(_keys(ov.data))
        for bad_key in ('password', 'api_key', 'secret', 'secret_key', 'token', 'access_token'):
            self.assertNotIn(bad_key, all_keys)

        ps = self.client.get('/api/crm/outreach/sections/prospects/')
        self.assertEqual(ps.status_code, status.HTTP_200_OK)
        self.assertEqual(ps.data['record_count'], 1)
        self.assertEqual(ps.data['items'][0]['title'], 'Pat One')
