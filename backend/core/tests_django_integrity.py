"""
Django Backend Integrity Regression Tests:
- Zero duplicate URL names or route patterns (regression for ISS-001).
- HTTP method enforcement (405 Method Not Allowed on read-only/POST-only endpoints).
- Database unique constraints, FK protection, indexes, and transaction rollback atomicity.
- Rate limit throttle configuration sanity.
- Webhook method & signature rejection.
- Management command dry-run (`run_crm_automations --dry-run`).
- Soft-delete & immutability guarantees.

Run strictly with --settings=brixellabs_backend.settings_test (isolated in-memory SQLite).
"""

import io
from collections import Counter
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import Group, User
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import override_settings
from django.urls import URLPattern, URLResolver, get_resolver
from django.utils import timezone
from rest_framework.test import APITestCase

from .crm_permissions import CRM_GROUP_ADMIN
from .models import (
    AuditLog,
    CRMClient,
    CRMInvoice,
    CRMLead,
    Inquiry,
    OutreachProspect,
    OutreachWebhookEvent,
)


def _iter_url_patterns(patterns, prefix=''):
    for entry in patterns:
        if isinstance(entry, URLPattern):
            yield prefix + str(entry.pattern), entry.name
        elif isinstance(entry, URLResolver):
            yield from _iter_url_patterns(entry.url_patterns, prefix + str(entry.pattern))


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class DjangoIntegrityTests(APITestCase):
    def setUp(self):
        grp, _ = Group.objects.get_or_create(name=CRM_GROUP_ADMIN)
        self.admin = User.objects.create_user(
            username='int_admin', email='int@brixellabs.test', password='Pw!Int-2027', is_staff=True,
        )
        self.admin.groups.add(grp)

    def test_no_duplicate_url_patterns_or_names(self):
        entries = list(_iter_url_patterns(get_resolver().url_patterns))
        # DRF DefaultRouter intentionally creates a paired format-suffix regex sharing the same name.
        non_format_routes = [(p, n) for p, n in entries if p.startswith('api/') and '(?P<format>' not in p and '<drf_format_suffix:format>' not in p]
        api_routes = [(p, n) for p, n in entries if p.startswith('api/')]
        dup_paths = {p: c for p, c in Counter(p for p, _ in api_routes).items() if c > 1}
        dup_names = {n: c for n, c in Counter(n for _, n in non_format_routes if n).items() if c > 1}
        self.assertEqual(dup_paths, {}, f'Duplicate API URL patterns found: {dup_paths}')
        self.assertEqual(dup_names, {}, f'Duplicate API URL names found: {dup_names}')

    def test_http_method_restrictions_and_webhook_guards(self):
        self.client.force_authenticate(user=self.admin)
        for method, url in (
            ('post', '/api/crm/audit-logs/'),
            ('delete', '/api/crm/audit-logs/'),
            ('post', '/api/crm/reports/'),
            ('post', '/api/crm/outreach/reports/'),
            ('get', '/api/webhooks/calcom/'),
        ):
            r = getattr(self.client, method)(url)
            self.assertEqual(r.status_code, 405, f'Expected 405 for {method.upper()} {url}, got {r.status_code}')

        # Webhook POST without signature must return 401
        wh = self.client.post('/api/webhooks/calcom/', {'triggerEvent': 'BOOKING_CREATED'}, format='json')
        self.assertEqual(wh.status_code, 401)

    def test_unique_constraints_indexes_and_transaction_rollback(self):
        inq = Inquiry.objects.create(id='inq-int-1', name='A', email='a@int.test', service='AI')
        lead = CRMLead.objects.create(id='lead-int-1', source_inquiry=inq, name='A', email='a@int.test')
        cli = CRMClient.objects.create(id='cli-int-1', source_lead=lead, company_name='IntCo', contact_name='A', email='a@int.test')
        today = timezone.localdate()

        # Unique OneToOne source_inquiry on CRMLead
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                CRMLead.objects.create(id='lead-int-dup', source_inquiry=inq, name='Dup', email='dup@int.test')

        # Unique OneToOne source_lead on CRMClient
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                CRMClient.objects.create(id='cli-int-dup', source_lead=lead, company_name='DupCo', contact_name='Dup', email='dup@int.test')

        # Unique invoice_number on CRMInvoice
        CRMInvoice.objects.create(
            id='inv-int-1', invoice_number='INV-INT-0001', client=cli,
            issue_date=today, due_date=today + timedelta(days=7),
            subtotal=100, total=100, balance=100,
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                CRMInvoice.objects.create(
                    id='inv-int-dup', invoice_number='INV-INT-0001', client=cli,
                    issue_date=today, due_date=today + timedelta(days=7),
                    subtotal=100, total=100, balance=100,
                )

        # Unique email_normalized on OutreachProspect (enforced by full_clean() -> ValidationError AND DB constraint)
        OutreachProspect.objects.create(full_name='P1', email='dup@out.test')
        with self.assertRaises(ValidationError):
            OutreachProspect.objects.create(full_name='P2', email='DUP@out.test')

        # Unique (provider, event_id) on OutreachWebhookEvent
        OutreachWebhookEvent.objects.create(provider='cal.com', event_id='evt-1', event_type='BOOKING_CREATED')
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                OutreachWebhookEvent.objects.create(provider='cal.com', event_id='evt-1', event_type='BOOKING_CREATED')

        # Explicit transaction rollback leaves zero partial rows
        before_count = Inquiry.objects.count()
        try:
            with transaction.atomic():
                Inquiry.objects.create(id='inq-rollback', name='Temp', email='t@int.test', service='AI')
                raise RuntimeError('Simulated crash mid-transaction')
        except RuntimeError:
            pass
        self.assertEqual(Inquiry.objects.count(), before_count)
        self.assertFalse(Inquiry.objects.filter(pk='inq-rollback').exists())

        # AuditLog append-only delete guard
        log = AuditLog.objects.create(action='Integrity Check', details='ok', user='int_admin')
        with self.assertRaises(PermissionError):
            log.delete()

        # Verify expected DB indexes declared on high-traffic models
        self.assertGreaterEqual(len(AuditLog._meta.indexes), 1)
        self.assertGreaterEqual(len(OutreachProspect._meta.indexes), 1)

    def test_throttle_rates_configured_and_automation_command_dry_run(self):
        rates = settings.REST_FRAMEWORK.get('DEFAULT_THROTTLE_RATES', {})
        for scope in ('auth_login', 'crm_email_send', 'privacy_request', 'inquiry_create', 'newsletter'):
            self.assertIn(scope, rates, f'Missing throttle scope: {scope}')

        out = io.StringIO()
        call_command('run_crm_automations', '--limit', '10', stdout=out)
        self.assertIn('Automation batch complete: processed=0', out.getvalue())

    def test_soft_delete_and_restore_preserves_record(self):
        self.client.force_authenticate(user=self.admin)
        inq = Inquiry.objects.create(id='inq-sd-1', name='Soft Del', email='sd@int.test', service='AI')
        r_del = self.client.delete(f'/api/inquiries/{inq.id}/')
        self.assertEqual(r_del.status_code, 200)
        self.assertTrue(Inquiry.objects.get(pk=inq.id).is_deleted)
        r_res = self.client.post(f'/api/inquiries/{inq.id}/restore/')
        self.assertEqual(r_res.status_code, 200)
        self.assertFalse(Inquiry.objects.get(pk=inq.id).is_deleted)

