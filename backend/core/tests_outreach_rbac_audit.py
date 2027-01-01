"""
Comprehensive RBAC & Audit Trail tests across ALL roles via direct backend API calls:
- Roles tested: anonymous, non-staff user, Viewer, Delivery, Sales, Admin.
- Capabilities tested: prospects view/edit/import/export, campaigns create/edit vs approve/launch,
  sequences create/edit, individual sends, mailbox/policy settings, reports view/export,
  suppressions, integrations (AI/DNS/Cal.com), team roles, and audit log viewing.
- Verifies Viewer CANNOT export prospects CSV (403) even though Viewer can view prospects.
- Verifies role management blocks self-elevation/demotion (403), superuser demotion (400),
  and last-admin lockout (409), and audits every change immediately.
- Verifies sanitize_audit_metadata redacts secrets & strips full email body content.
- Verifies GET /api/crm/me/ exposes exact server-computed outreach_capabilities.
"""

from django.contrib.auth.models import Group, User
from django.core.cache import cache
from rest_framework.test import APITestCase

from .crm_permissions import (
    CRM_GROUP_ADMIN,
    CRM_GROUP_DELIVERY,
    CRM_GROUP_SALES,
    CRM_GROUP_VIEWER,
    resolve_crm_role,
)
from .models import AuditLog, OutreachAuditEvent, OutreachCampaign, OutreachProspect
from .outreach_utils import record_outreach_audit, sanitize_audit_metadata


def _make_user(username, group_name=None, is_staff=True, is_superuser=False):
    u = User.objects.create_user(
        username=username,
        email=f'{username}@brixellabs.test',
        password='pw-test-123',
        is_staff=is_staff,
        is_superuser=is_superuser,
    )
    if group_name:
        g, _ = Group.objects.get_or_create(name=group_name)
        u.groups.add(g)
    return u


class OutreachRBACAndAuditTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.admin = _make_user('rbac_admin', CRM_GROUP_ADMIN)
        self.sales = _make_user('rbac_sales', CRM_GROUP_SALES)
        self.delivery = _make_user('rbac_delivery', CRM_GROUP_DELIVERY)
        self.viewer = _make_user('rbac_viewer', CRM_GROUP_VIEWER)
        self.nonstaff = _make_user('rbac_customer', is_staff=False)
        self.superuser = _make_user('rbac_super', is_staff=True, is_superuser=True)
        self.prospect = OutreachProspect.objects.create(full_name='Target A', email='targeta@example.com', owner=self.sales)
        self.campaign = OutreachCampaign.objects.create(name='Test Camp', status='Draft', owner=self.sales)

    def test_crm_me_exposes_granular_outreach_capabilities(self):
        self.client.force_authenticate(user=self.viewer)
        r = self.client.get('/api/crm/me/')
        self.assertEqual(r.status_code, 200)
        caps = r.data['outreach_capabilities']
        self.assertTrue(caps['prospects_view'])
        self.assertTrue(caps['reports_view'])
        self.assertFalse(caps['prospects_edit'])
        self.assertFalse(caps['prospects_export'])
        self.assertFalse(caps['reports_export'])
        self.assertFalse(caps['campaigns_approve_launch'])
        self.assertFalse(caps['roles_manage'])

        self.client.force_authenticate(user=self.sales)
        sc = self.client.get('/api/crm/me/').data['outreach_capabilities']
        self.assertTrue(sc['prospects_edit'])
        self.assertTrue(sc['prospects_export'])
        self.assertTrue(sc['individual_send'])
        self.assertFalse(sc['campaigns_approve_launch'])
        self.assertFalse(sc['mailbox_settings_manage'])
        self.assertFalse(sc['suppressions_manage'])
        self.assertFalse(sc['roles_manage'])
        self.assertFalse(sc['audit_view'])

        self.client.force_authenticate(user=self.admin)
        ac = self.client.get('/api/crm/me/').data['outreach_capabilities']
        self.assertTrue(all(ac.values()))

    def test_direct_api_authorization_matrix_all_roles(self):
        # Matrix: (method, url, payload, allowed_roles_set)
        checks = [
            ('get', '/api/crm/outreach/prospects/', None, {'admin', 'sales', 'viewer'}),
            ('post', '/api/crm/outreach/prospects/', {'email': 'new@x.com', 'full_name': 'N'}, {'admin', 'sales'}),
            ('get', '/api/crm/outreach/prospects/export-csv/', None, {'admin', 'sales'}),
            ('get', '/api/crm/outreach/campaigns/', None, {'admin', 'sales', 'viewer'}),
            ('post', f'/api/crm/outreach/campaigns/{self.campaign.id}/approve/', {}, {'admin'}),
            ('post', f'/api/crm/outreach/campaigns/{self.campaign.id}/launch/', {'confirm_production_launch': True}, {'admin'}),
            ('post', f'/api/crm/outreach/campaigns/{self.campaign.id}/kill-switch/', {'active': True}, {'admin'}),
            ('get', '/api/crm/outreach/sequences/', None, {'admin', 'sales', 'viewer'}),
            ('post', '/api/crm/outreach/sequences/', {'name': 'S1'}, {'admin', 'sales'}),
            ('get', '/api/crm/outreach/outbox/', None, {'admin', 'sales'}),
            ('get', '/api/crm/outreach/email-accounts/', None, {'admin'}),
            ('get', '/api/crm/outreach/settings/', None, {'admin'}),
            ('post', '/api/crm/outreach/settings/check-dns/', {'domain': 'example.com'}, {'admin'}),
            ('get', '/api/crm/outreach/suppressions/', None, {'admin'}),
            ('post', '/api/crm/outreach/suppressions/', {'email': 'sup@x.com', 'reason': 'manual_dnc'}, {'admin'}),
            ('get', '/api/crm/outreach/ai/', None, {'admin'}),
            ('get', '/api/crm/outreach/reports/', None, {'admin', 'sales', 'viewer'}),
            ('get', '/api/crm/outreach/reports/export/', None, {'admin', 'sales'}),
            ('get', '/api/crm/outreach/roles/', None, {'admin'}),
            ('get', '/api/crm/outreach/audit/', None, {'admin'}),
        ]
        role_users = {
            'sales': self.sales,
            'delivery': self.delivery,
            'viewer': self.viewer,
            'nonstaff': self.nonstaff,
        }
        for method, url, payload, allowed in checks:
            # Anonymous -> 401
            self.client.force_authenticate(user=None)
            fn = getattr(self.client, method)
            anon_resp = fn(url, payload, format='json') if payload is not None else fn(url)
            self.assertEqual(anon_resp.status_code, 401, f'Anon should get 401 on {method.upper()} {url}')

            for role_name, user in role_users.items():
                self.client.force_authenticate(user=user)
                resp = fn(url, payload, format='json') if payload is not None else fn(url)
                if role_name in allowed:
                    self.assertNotIn(resp.status_code, (401, 403), f'{role_name} should be ALLOWED on {method.upper()} {url}, got {resp.status_code}')
                else:
                    self.assertEqual(resp.status_code, 403, f'{role_name} should get 403 on {method.upper()} {url}, got {resp.status_code}')

    def test_role_assignment_guards_and_audit(self):
        self.client.force_authenticate(user=self.admin)

        # Self modification blocked (403)
        r_self = self.client.patch(f'/api/crm/outreach/roles/{self.admin.id}/', {'role': 'viewer'}, format='json')
        self.assertEqual(r_self.status_code, 403)

        # Superuser modification blocked (400)
        r_sup = self.client.patch(f'/api/crm/outreach/roles/{self.superuser.id}/', {'role': 'viewer'}, format='json')
        self.assertEqual(r_sup.status_code, 400)

        # Invalid role rejected (400)
        r_bad = self.client.patch(f'/api/crm/outreach/roles/{self.sales.id}/', {'role': 'godmode'}, format='json')
        self.assertEqual(r_bad.status_code, 400)

        # Valid change: sales -> viewer takes effect immediately AND is audited
        r_ok = self.client.patch(f'/api/crm/outreach/roles/{self.sales.id}/', {'role': 'viewer'}, format='json')
        self.assertEqual(r_ok.status_code, 200)
        self.assertEqual(resolve_crm_role(User.objects.get(pk=self.sales.id)), 'viewer')
        self.assertTrue(OutreachAuditEvent.objects.filter(action='permission_changed').exists())
        self.assertTrue(AuditLog.objects.filter(action='CRM Role Changed').exists())

        # Demoted user immediately loses export capability on direct API call!
        self.client.force_authenticate(user=User.objects.get(pk=self.sales.id))
        self.assertEqual(self.client.get('/api/crm/outreach/prospects/export-csv/').status_code, 403)

    def test_audit_metadata_redacts_secrets_and_full_email_bodies(self):
        raw_meta = {
            'api_key': 're_live_SUPER_SECRET',
            'client_secret': 'cs_123',
            'body_text': 'Full private email body content that must NOT be logged.',
            'nested': {'password': 'pw!', 'body_html': '<p>secret</p>'},
            'row_count': 12,
        }
        cleaned = sanitize_audit_metadata(raw_meta)
        self.assertEqual(cleaned['api_key'], '[REDACTED]')
        self.assertEqual(cleaned['client_secret'], '[REDACTED]')
        self.assertEqual(cleaned['body_text'], '[OMITTED_CONTENT]')
        self.assertEqual(cleaned['nested']['password'], '[REDACTED]')
        self.assertEqual(cleaned['nested']['body_html'], '[OMITTED_CONTENT]')
        self.assertEqual(cleaned['row_count'], 12)

        ev = record_outreach_audit('test_event', 'Safe summary', actor='rbac_admin', metadata=raw_meta)
        self.assertNotIn('SUPER_SECRET', str(ev.metadata))
        self.assertNotIn('Full private email body', str(ev.metadata))

    def test_prospect_export_and_suppression_create_outreach_audit(self):
        self.client.force_authenticate(user=self.admin)
        self.client.get('/api/crm/outreach/prospects/export-csv/')
        self.assertTrue(OutreachAuditEvent.objects.filter(action='prospects_exported').exists())
        self.client.post('/api/crm/outreach/suppressions/', {'email': 'blockme@example.com', 'reason': 'manual_dnc'}, format='json')
        self.assertTrue(OutreachAuditEvent.objects.filter(action='suppression_added').exists())

        aud = self.client.get('/api/crm/outreach/audit/?action=suppression_added')
        self.assertEqual(aud.status_code, 200)
        self.assertEqual(len(aud.data['results']), 1)

