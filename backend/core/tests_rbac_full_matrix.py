"""
Full Server-Side RBAC Permission Matrix, IDOR & Privilege Escalation Tests.

Verifies across all real roles (anon, non_staff, inactive_staff, viewer, delivery, sales, admin):
- Legacy bypass fixes (CRITICAL privilege escalation regressions):
  1. /api/audit-logs/ strictly CRM Admin only + secret redaction.
  2. /api/settings/ hides internal crm_*/outreach_* keys from non-admins; writes Admin only.
  3. /api/services/, /api/portfolio/, /api/team/ writes strictly Admin only; public GET intact.
  4. /api/newsletter/ public POST, Admin/Sales read, Admin-only edit/delete.
  5. /api/cache/metrics/ strictly Admin only.
- Object ID substitution & cross-role isolation:
  - Private notes (lead vs client notes, Delivery blocked from lead notes, Viewer blocked from all).
  - Confidential emails (Delivery blocked from proposal/lead/inquiry emails, Viewer blocked from all).
  - Financial records (invoices/payments/PDF/send strictly Admin only).
  - Campaign approve/launch/kill-switch & mailbox/AI/settings/role management strictly Admin only.
  - Inactive staff account denied everywhere even with CRM Admin group.

Run strictly with --settings=brixellabs_backend.settings_test (isolated in-memory SQLite).
"""

from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from .crm_permissions import (
    CRM_GROUP_ADMIN,
    CRM_GROUP_DELIVERY,
    CRM_GROUP_SALES,
    CRM_GROUP_VIEWER,
)
from .models import (
    AuditLog,
    CRMClient,
    CRMDeal,
    CRMEmailLog,
    CRMInvoice,
    CRMLead,
    CRMPrivateNote,
    CRMProposal,
    Inquiry,
    NewsletterSubscriber,
    OutreachCampaign,
    PortfolioItem,
    Service,
    SiteSetting,
    TeamMember,
)


def _mk_user(username, group_name=None, is_staff=True, is_active=True):
    u = User.objects.create_user(
        username=username,
        email=f'{username}@brixellabs.test',
        password='Pw!Matrix-2027',
        is_staff=is_staff,
        is_active=is_active,
    )
    if group_name:
        g, _ = Group.objects.get_or_create(name=group_name)
        u.groups.add(g)
    return u


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class FullRBACMatrixTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.admin = _mk_user('mx_admin', CRM_GROUP_ADMIN)
        self.sales = _mk_user('mx_sales', CRM_GROUP_SALES)
        self.delivery = _mk_user('mx_delivery', CRM_GROUP_DELIVERY)
        self.viewer = _mk_user('mx_viewer', CRM_GROUP_VIEWER)
        self.non_staff = _mk_user('mx_nonstaff', is_staff=False)
        self.inactive_admin = _mk_user('mx_inactive', CRM_GROUP_ADMIN, is_staff=True, is_active=False)

        self.roles = [
            ('anon', None),
            ('non_staff', self.non_staff),
            ('inactive', self.inactive_admin),
            ('viewer', self.viewer),
            ('delivery', self.delivery),
            ('sales', self.sales),
            ('admin', self.admin),
        ]

        # Seed records for direct ID / IDOR checks
        SiteSetting.objects.create(key='company_public_meta', value={'name': 'BrixelLabs'})
        SiteSetting.objects.create(key='crm_config', value={'company': {'email': 'internal@brixellabs.test'}})
        SiteSetting.objects.create(key='outreach_settings', value={'rate_limits': {'daily_send_cap': 25}})
        SiteSetting.objects.create(key='outreach_email_accounts', value={'sender_email': 'private@brixellabs.test'})
        SiteSetting.objects.create(key='outreach_ai_config', value={'provider': 'gemini'})
        SiteSetting.objects.create(key='crm_notification_prefs', value={'new_inquiry': True})

        self.svc = Service.objects.create(id='svc-mx', title='AI Studio', active=True)
        self.pf = PortfolioItem.objects.create(id='pf-mx', title='Case MX')
        self.tm = TeamMember.objects.create(id='tm-mx', name='Alice', role='Lead', status='Active')
        self.sub = NewsletterSubscriber.objects.create(email='sub-mx@example.test')
        AuditLog.objects.create(
            action='Security Test',
            details='Bearer eyJsuper.secret.tok password=rawpass123',
            user='mx_admin',
        )

        self.inq = Inquiry.objects.create(id='inq-mx', name='Lead A', email='leada@ex.test', service='AI')
        self.lead = CRMLead.objects.create(id='lead-mx', source_inquiry=self.inq, name='Lead A', email='leada@ex.test', owner=self.sales)
        self.client_obj = CRMClient.objects.create(id='cli-mx', company_name='Acme MX', contact_name='Lead A', email='leada@ex.test', owner=self.sales)
        self.deal = CRMDeal.objects.create(id='deal-mx', client=self.client_obj, lead=self.lead, title='Deal MX', estimated_value=1000, owner=self.sales)
        self.proposal = CRMProposal.objects.create(id='prop-mx', deal=self.deal, title='Prop MX', recipient_email='leada@ex.test', total_value=Decimal('1000.00'))

        self.lead_note = CRMPrivateNote.objects.create(id='note-lead-mx', lead=self.lead, body='SECRET_LEAD_NOTE', author=self.sales, author_username='mx_sales')
        self.client_note = CRMPrivateNote.objects.create(id='note-cli-mx', client=self.client_obj, body='CLIENT_DELIVERY_NOTE', author=self.admin, author_username='mx_admin')

        self.prop_email_log = CRMEmailLog.objects.create(
            id='eml-prop-mx', proposal=self.proposal, client=self.client_obj,
            recipient_email='leada@ex.test', subject='Confidential Proposal', body_text='Secret terms',
            delivery_status='accepted', sent_by_user=self.sales, sent_by_username='mx_sales',
        )
        self.cli_email_log = CRMEmailLog.objects.create(
            id='eml-cli-mx', client=self.client_obj,
            recipient_email='leada@ex.test', subject='Delivery Update', body_text='Status OK',
            delivery_status='accepted', sent_by_user=self.delivery, sent_by_username='mx_delivery',
        )

        today = timezone.localdate()
        self.invoice = CRMInvoice.objects.create(
            id='inv-mx', invoice_number='INV-MX-0001', client=self.client_obj,
            issue_date=today, due_date=today + timedelta(days=7),
            subtotal=Decimal('500.00'), total=Decimal('500.00'), balance=Decimal('500.00'),
        )
        self.campaign = OutreachCampaign.objects.create(name='MX Camp', status='Draft', owner=self.sales)

    def _assert_matrix(self, checks):
        """checks: list of (method, url, body, allowed_role_set)."""
        for method, url, body, allowed in checks:
            for role, user in self.roles:
                self.client.force_authenticate(user=user)
                fn = getattr(self.client, method)
                resp = fn(url, body, format='json') if body is not None else fn(url)
                if role in allowed:
                    self.assertNotIn(
                        resp.status_code, (401, 403),
                        f'{role} unexpectedly denied ({resp.status_code}) on {method.upper()} {url}',
                    )
                else:
                    expected = (401, 403) if role in ('anon', 'inactive') else (403,)
                    self.assertIn(
                        resp.status_code, expected,
                        f'PRIVILEGE ESCALATION: {role} got {resp.status_code} on {method.upper()} {url}',
                    )

    def test_legacy_privilege_escalation_regressions(self):
        # 1. /api/audit-logs/ & /api/cache/metrics/ strictly Admin only + secret redaction
        self._assert_matrix([
            ('get', '/api/audit-logs/', None, {'admin'}),
            ('get', '/api/cache/metrics/', None, {'admin'}),
            ('delete', '/api/cache/metrics/', None, {'admin'}),
        ])
        self.client.force_authenticate(user=self.admin)
        raw_logs = self.client.get('/api/audit-logs/')
        self.assertEqual(raw_logs.status_code, 200)
        self.assertNotIn('eyJsuper.secret.tok', str(raw_logs.data))
        self.assertNotIn('rawpass123', str(raw_logs.data))

        # 2. /api/settings/ hides ALL internal keys from non-admins & blocks direct retrieve/PATCH/DELETE
        internal_keys = (
            'crm_config', 'crm_notification_prefs', 'outreach_settings',
            'outreach_email_accounts', 'outreach_ai_config',
        )
        for role, user in self.roles:
            self.client.force_authenticate(user=user)
            lst = self.client.get('/api/settings/')
            self.assertEqual(lst.status_code, 200)
            keys = {row['key'] for row in lst.data}
            self.assertIn('company_public_meta', keys)
            if role == 'admin':
                self.assertTrue(set(internal_keys).issubset(keys))
            else:
                self.assertEqual(keys.intersection(internal_keys), set(), f'{role} leaked internal settings keys!')

        for key in internal_keys:
            self._assert_matrix([
                ('get', f'/api/settings/{key}/', None, {'admin'}),
                ('patch', f'/api/settings/{key}/', {'value': {'tampered': True}}, {'admin'}),
                ('delete', f'/api/settings/{key}/', None, {'admin'}),
            ])

        # 3. Public catalog writes strictly Admin only (Viewer/Sales/Delivery blocked!)
        self._assert_matrix([
            ('post', '/api/services/', {'id': 'svc-x', 'title': 'Hack'}, {'admin'}),
            ('patch', f'/api/services/{self.svc.id}/', {'title': 'Hack'}, {'admin'}),
            ('delete', f'/api/services/{self.svc.id}/', None, {'admin'}),
            ('post', '/api/portfolio/', {'id': 'pf-x', 'title': 'Hack'}, {'admin'}),
            ('patch', f'/api/portfolio/{self.pf.id}/', {'title': 'Hack'}, {'admin'}),
            ('post', '/api/team/', {'id': 'tm-x', 'name': 'Hack'}, {'admin'}),
            ('patch', f'/api/team/{self.tm.id}/', {'name': 'Hack'}, {'admin'}),
        ])

        # 4. Newsletter PII strictly Admin/Sales read, Admin-only delete
        self._assert_matrix([
            ('get', '/api/newsletter/', None, {'admin', 'sales'}),
            ('patch', f'/api/newsletter/{self.sub.id}/', {'email': 'x@ex.test'}, {'admin'}),
            ('delete', f'/api/newsletter/{self.sub.id}/', None, {'admin'}),
        ])

    def test_crm_and_outreach_module_permission_matrix(self):
        target_staff = _mk_user('mx_target_sales', CRM_GROUP_SALES)
        self._assert_matrix([
            # Private notes (object ID substitution)
            ('get', f'/api/crm/leads/{self.lead.id}/notes/', None, {'admin', 'sales'}),
            ('post', f'/api/crm/leads/{self.lead.id}/notes/', {'body': 'Note'}, {'admin', 'sales'}),
            ('get', f'/api/crm/notes/{self.lead_note.id}/', None, {'admin', 'sales'}),
            ('patch', f'/api/crm/notes/{self.lead_note.id}/', {'body': 'Edit'}, {'admin', 'sales'}),
            ('get', f'/api/crm/clients/{self.client_obj.id}/notes/', None, {'admin', 'sales', 'delivery'}),
            ('get', f'/api/crm/notes/{self.client_note.id}/', None, {'admin', 'sales', 'delivery'}),

            # Confidential email & history
            ('get', '/api/crm/emails/history/', None, {'admin', 'sales', 'delivery'}),
            ('post', '/api/crm/emails/send/', {'target_type': 'proposal', 'target_id': self.proposal.id, 'subject': 'Hi', 'body': 'Hello world'}, {'admin', 'sales'}),
            ('post', '/api/crm/emails/send/', {'target_type': 'lead', 'target_id': self.lead.id, 'subject': 'Hi', 'body': 'Hello world'}, {'admin', 'sales'}),

            # Financial records (strictly Admin only)
            ('get', '/api/crm/invoices/', None, {'admin'}),
            ('post', '/api/crm/invoices/', {}, {'admin'}),
            ('get', f'/api/crm/invoices/{self.invoice.id}/', None, {'admin'}),
            ('get', f'/api/crm/invoices/{self.invoice.id}/pdf/', None, {'admin'}),
            ('post', f'/api/crm/invoices/{self.invoice.id}/payments/', {}, {'admin'}),
            ('post', f'/api/crm/invoices/{self.invoice.id}/send/', {}, {'admin'}),

            # Campaign approve / launch / kill-switch & Outreach mailbox/AI/settings/roles
            ('post', f'/api/crm/outreach/campaigns/{self.campaign.id}/approve/', {'approval_note': 'OK'}, {'admin'}),
            ('post', f'/api/crm/outreach/campaigns/{self.campaign.id}/launch/', {'confirm_production_launch': True}, {'admin'}),
            ('post', f'/api/crm/outreach/campaigns/{self.campaign.id}/kill-switch/', {'active': True}, {'admin'}),
            ('get', '/api/crm/outreach/email-accounts/', None, {'admin'}),
            ('patch', '/api/crm/outreach/email-accounts/', {'sender_name': 'X'}, {'admin'}),
            ('post', '/api/crm/outreach/email-accounts/disconnect/', {}, {'admin'}),
            ('get', '/api/crm/outreach/ai/', None, {'admin'}),
            ('patch', '/api/crm/outreach/ai/', {'provider': 'none'}, {'admin'}),
            ('get', '/api/crm/outreach/settings/', None, {'admin'}),
            ('patch', '/api/crm/outreach/settings/', {}, {'admin'}),
            ('get', '/api/crm/outreach/roles/', None, {'admin'}),
            ('patch', f'/api/crm/outreach/roles/{target_staff.id}/', {'role': 'viewer'}, {'admin'}),
            ('get', '/api/crm/settings/', None, {'admin'}),
            ('patch', '/api/crm/settings/', {}, {'admin'}),
            ('get', '/api/crm/audit-logs/', None, {'admin'}),
            ('get', '/api/crm/reports/export/', None, {'admin'}),
        ])

        # Delivery substituting confidential proposal email log ID -> MUST return 404 (scoped out!)
        self.client.force_authenticate(user=self.delivery)
        self.assertEqual(self.client.get(f'/api/crm/emails/history/{self.prop_email_log.id}/').status_code, 404)
        self.assertEqual(self.client.get(f'/api/crm/emails/history/{self.cli_email_log.id}/').status_code, 200)

        # Admin self-role-modification blocked (403)
        self.client.force_authenticate(user=self.admin)
        self.assertEqual(
            self.client.patch(f'/api/crm/outreach/roles/{self.admin.id}/', {'role': 'viewer'}, format='json').status_code,
            403,
        )

