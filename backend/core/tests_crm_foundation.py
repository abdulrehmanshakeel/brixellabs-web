"""
CRM foundation authorization, RBAC, and route tests.
Run strictly with --settings=brixellabs_backend.settings_test (isolated in-memory SQLite).
"""

from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from core.crm_permissions import (
    CRM_GROUP_ADMIN,
    CRM_GROUP_DELIVERY,
    CRM_GROUP_SALES,
    CRM_GROUP_VIEWER,
)
from core.models import AuditLog, Inquiry


class CRMFoundationSecurityTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

        self.admin_group, _ = Group.objects.get_or_create(name=CRM_GROUP_ADMIN)
        self.sales_group, _ = Group.objects.get_or_create(name=CRM_GROUP_SALES)
        self.delivery_group, _ = Group.objects.get_or_create(name=CRM_GROUP_DELIVERY)
        self.viewer_group, _ = Group.objects.get_or_create(name=CRM_GROUP_VIEWER)

        self.non_staff = User.objects.create_user(
            username='crm_nonstaff',
            email='nonstaff@example.test',
            password='TestPassword!123',
            is_staff=False,
        )
        # Even if mistakenly added to a CRM group, non-staff must remain blocked
        self.non_staff.groups.add(self.sales_group)

        self.legacy_staff = User.objects.create_user(
            username='crm_legacy_staff',
            email='legacy@example.test',
            password='TestPassword!123',
            is_staff=True,
        )

        self.sales_user = User.objects.create_user(
            username='crm_sales',
            email='sales@example.test',
            password='TestPassword!123',
            is_staff=True,
        )
        self.sales_user.groups.add(self.sales_group)

        self.delivery_user = User.objects.create_user(
            username='crm_delivery',
            email='delivery@example.test',
            password='TestPassword!123',
            is_staff=True,
        )
        self.delivery_user.groups.add(self.delivery_group)

        self.viewer_user = User.objects.create_user(
            username='crm_viewer',
            email='viewer@example.test',
            password='TestPassword!123',
            is_staff=True,
        )
        self.viewer_user.groups.add(self.viewer_group)

        Inquiry.objects.create(
            id='inq-crm-test',
            name='Prospect One',
            email='prospect1@example.test',
            company='Acme Labs',
            service='Web Development',
            status='New',
            priority='Medium',
        )

    def test_anonymous_cannot_access_crm_routes(self):
        for url in (
            '/api/crm/me/',
            '/api/crm/overview/',
            '/api/crm/sections/leads/',
            '/api/crm/sections/invoices/',
        ):
            resp = self.client.get(url)
            self.assertIn(
                resp.status_code,
                (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN),
                f'Anonymous user unexpectedly allowed on {url}',
            )

    def test_non_staff_cannot_access_crm_even_with_group(self):
        self.client.force_authenticate(user=self.non_staff)
        for url in (
            '/api/crm/me/',
            '/api/crm/overview/',
            '/api/crm/sections/leads/',
        ):
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_legacy_staff_defaults_to_crm_admin(self):
        self.client.force_authenticate(user=self.legacy_staff)
        me = self.client.get('/api/crm/me/')
        self.assertEqual(me.status_code, status.HTTP_200_OK)
        self.assertEqual(me.data['role'], 'admin')
        self.assertTrue(me.data['can_write'])
        self.assertIn('invoices', me.data['allowed_sections'])

        overview = self.client.get('/api/crm/overview/')
        self.assertEqual(overview.status_code, status.HTTP_200_OK)
        self.assertEqual(overview.data['metrics']['totalLeads'], 1)
        self.assertEqual(len(overview.data['recentLeads']), 1)

    def test_sales_role_allowed_sales_sections_and_blocked_from_invoices(self):
        self.client.force_authenticate(user=self.sales_user)

        leads = self.client.get('/api/crm/sections/leads/')
        self.assertEqual(leads.status_code, status.HTTP_200_OK)
        self.assertEqual(leads.data['existing_record_count'], 1)
        self.assertTrue(leads.data['can_write'])

        # Direct URL access to restricted section must return 403 and log AuditLog
        invoices = self.client.get('/api/crm/sections/invoices/')
        self.assertEqual(invoices.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(
            AuditLog.objects.filter(
                action='CRM Access Denied',
                user='crm_sales',
            ).exists()
        )

    def test_delivery_role_cannot_see_lead_counts_or_leads_section(self):
        self.client.force_authenticate(user=self.delivery_user)

        overview = self.client.get('/api/crm/overview/')
        self.assertEqual(overview.status_code, status.HTTP_200_OK)
        self.assertIsNone(overview.data['metrics']['totalLeads'])
        self.assertEqual(overview.data['recentLeads'], [])

        leads = self.client.get('/api/crm/sections/leads/')
        self.assertEqual(leads.status_code, status.HTTP_403_FORBIDDEN)

        projects = self.client.get('/api/crm/sections/projects/')
        self.assertEqual(projects.status_code, status.HTTP_200_OK)

    def test_viewer_role_is_read_only_and_blocked_from_invoices(self):
        self.client.force_authenticate(user=self.viewer_user)

        me = self.client.get('/api/crm/me/')
        self.assertEqual(me.status_code, status.HTTP_200_OK)
        self.assertEqual(me.data['role'], 'viewer')
        self.assertFalse(me.data['can_write'])

        clients = self.client.get('/api/crm/sections/clients/')
        self.assertEqual(clients.status_code, status.HTTP_200_OK)
        self.assertFalse(clients.data['can_write'])

        invoices = self.client.get('/api/crm/sections/invoices/')
        self.assertEqual(invoices.status_code, status.HTTP_403_FORBIDDEN)

    def test_unknown_crm_section_returns_404_for_staff(self):
        self.client.force_authenticate(user=self.legacy_staff)
        resp = self.client.get('/api/crm/sections/does-not-exist/')
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_non_admin_roles_do_not_receive_audit_log_pii_in_overview(self):
        """Regression test: Sales, Delivery, and Viewer must not receive global AuditLog PII."""
        AuditLog.objects.create(
            action='GDPR Data Erasure Request Executed',
            details="Processed deletion for email 'sensitive-user@example.test'",
            user='Self-Service Privacy Portal',
        )

        # Admin DOES see audit activity
        self.client.force_authenticate(user=self.legacy_staff)
        admin_resp = self.client.get('/api/crm/overview/')
        self.assertEqual(admin_resp.status_code, status.HTTP_200_OK)
        self.assertTrue(admin_resp.data['canViewAudit'])
        self.assertTrue(admin_resp.data['canViewLeads'])
        self.assertGreaterEqual(len(admin_resp.data['recentActivity']), 1)

        # Sales, Delivery, Viewer MUST NOT see AuditLog entries
        for user, expect_leads in (
            (self.sales_user, True),
            (self.delivery_user, False),
            (self.viewer_user, True),
        ):
            self.client.force_authenticate(user=user)
            resp = self.client.get('/api/crm/overview/')
            self.assertEqual(resp.status_code, status.HTTP_200_OK)
            self.assertFalse(resp.data['canViewAudit'], f'{user.username} leaked audit logs')
            self.assertEqual(resp.data['recentActivity'], [], f'{user.username} leaked recentActivity')
            self.assertEqual(resp.data['canViewLeads'], expect_leads)

    def test_inactive_staff_is_rejected(self):
        inactive_staff = User.objects.create_user(
            username='crm_inactive_staff',
            email='inactive@example.test',
            password='TestPassword!123',
            is_staff=True,
            is_active=False,
        )
        self.client.force_authenticate(user=inactive_staff)
        for url in ('/api/crm/me/', '/api/crm/overview/', '/api/crm/sections/leads/'):
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_superuser_overrides_viewer_group_to_admin(self):
        su = User.objects.create_superuser(
            username='crm_su',
            email='su@example.test',
            password='TestPassword!123',
        )
        su.groups.add(self.viewer_group)
        self.client.force_authenticate(user=su)
        me = self.client.get('/api/crm/me/')
        self.assertEqual(me.status_code, status.HTTP_200_OK)
        self.assertEqual(me.data['role'], 'admin')
        self.assertTrue(me.data['can_write'])

    def test_multi_group_user_resolves_highest_privilege(self):
        multi = User.objects.create_user(
            username='crm_multi',
            email='multi@example.test',
            password='TestPassword!123',
            is_staff=True,
        )
        multi.groups.add(self.delivery_group, self.sales_group)
        self.client.force_authenticate(user=multi)
        me = self.client.get('/api/crm/me/')
        self.assertEqual(me.status_code, status.HTTP_200_OK)
        self.assertEqual(me.data['role'], 'sales')

    def test_section_slug_is_case_insensitive(self):
        self.client.force_authenticate(user=self.sales_user)
        resp = self.client.get('/api/crm/sections/LEADS/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['section'], 'leads')

    def test_write_methods_rejected_on_read_only_crm_foundation_routes(self):
        self.client.force_authenticate(user=self.legacy_staff)
        for method in ('post', 'put', 'patch', 'delete'):
            for url in ('/api/crm/me/', '/api/crm/overview/', '/api/crm/sections/leads/'):
                resp = getattr(self.client, method)(url, {}, format='json')
                self.assertEqual(
                    resp.status_code,
                    status.HTTP_405_METHOD_NOT_ALLOWED,
                    f'{method.upper()} {url} returned {resp.status_code}',
                )

    def test_explicit_crm_admin_group_grants_full_access(self):
        explicit_admin = User.objects.create_user(
            username='crm_explicit_admin',
            email='expadmin@example.test',
            password='TestPassword!123',
            is_staff=True,
        )
        explicit_admin.groups.add(self.admin_group)
        self.client.force_authenticate(user=explicit_admin)
        invoices = self.client.get('/api/crm/sections/invoices/')
        self.assertEqual(invoices.status_code, status.HTTP_200_OK)
        self.assertTrue(invoices.data['can_write'])
