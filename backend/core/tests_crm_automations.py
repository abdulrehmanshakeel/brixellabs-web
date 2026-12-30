"""
Comprehensive tests for the Safe Database-Driven CRM Automation Center:
- Strictly declarative: rejects arbitrary script/code/command keys & invalid triggers/fields/ops/actions
- Seeds all 6 approved default workflows idempotently (Cal.com workflow disabled honestly)
- Unit-tests every trigger, condition operator, action, delay & Asia/Karachi business hours shift
- Simulates retries with exponential backoff -> dead_letter + automation_failure alert + manual retry
- Duplicate event / idempotency key prevention & loop guard (depth >= 1)
- Cancellation on workflow disable, proposal response/status change, invoice Paid/Cancelled
- Dry-run mode produces zero external or database side effects
- Deal won skips cleanly when required client info is missing; creates client + task when present
- Strict RBAC: CRM Admin only (sales, delivery, viewer, non-staff, anon blocked)
- Management command `run_crm_automations` runs due queue cleanly

Run strictly with --settings=brixellabs_backend.settings_test (isolated in-memory SQLite).
"""

import io
import json
from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from core.automation_engine import (
    compute_scheduled_time,
    dry_run_workflow,
    enqueue_automation_event,
    evaluate_conditions,
    execute_run,
    process_due_runs,
    seed_default_workflows,
    validate_workflow_definition,
)
from core.crm_permissions import (
    CRM_GROUP_ADMIN,
    CRM_GROUP_DELIVERY,
    CRM_GROUP_SALES,
    CRM_GROUP_VIEWER,
)
from core.models import (
    CRMAutomationRun,
    CRMAutomationWorkflow,
    CRMClient,
    CRMDeal,
    CRMEmailLog,
    CRMInvoice,
    CRMLead,
    CRMNotification,
    CRMProposal,
    CRMTask,
    Inquiry,
)


class _FakeHTTPResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class CRMAutomationCenterTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

        admin_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_ADMIN)
        sales_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_SALES)
        delivery_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_DELIVERY)
        viewer_grp, _ = Group.objects.get_or_create(name=CRM_GROUP_VIEWER)

        self.non_staff = User.objects.create_user(username='au_nonstaff', email='ns@example.test', password='Pw!1234567890', is_staff=False)
        self.admin_user = User.objects.create_user(username='au_admin', email='adm@example.test', password='Pw!1234567890', is_staff=True)
        self.admin_user.groups.add(admin_grp)
        self.sales_user = User.objects.create_user(username='au_sales', email='sl@example.test', password='Pw!1234567890', is_staff=True)
        self.sales_user.groups.add(sales_grp)
        self.delivery_user = User.objects.create_user(username='au_deliv', email='dl@example.test', password='Pw!1234567890', is_staff=True)
        self.delivery_user.groups.add(delivery_grp)
        self.viewer_user = User.objects.create_user(username='au_viewer', email='vw@example.test', password='Pw!1234567890', is_staff=True)
        self.viewer_user.groups.add(viewer_grp)

    def test_validation_blocks_code_execution_and_invalid_definitions(self):
        for bad_kwargs, label in (
            ({'trigger_event': 'arbitrary_hook', 'conditions': [], 'actions': [{'type': 'notify_admin'}]}, 'bad trigger'),
            ({'trigger_event': 'inquiry_created', 'conditions': [{'field': 'password', 'operator': 'equals', 'value': 'x'}], 'actions': [{'type': 'notify_admin'}]}, 'bad field'),
            ({'trigger_event': 'inquiry_created', 'conditions': [{'field': 'email', 'operator': 'regex_eval', 'value': '.*'}], 'actions': [{'type': 'notify_admin'}]}, 'bad operator'),
            ({'trigger_event': 'inquiry_created', 'conditions': [], 'actions': [{'type': 'exec_python'}]}, 'bad action'),
            ({'trigger_event': 'inquiry_created', 'conditions': [], 'actions': [{'type': 'notify_admin', 'config': {'script': 'rm -rf /'}}]}, 'script key'),
            ({'trigger_event': 'inquiry_created', 'conditions': [], 'actions': [{'type': 'notify_admin'}], 'delay_minutes': -5}, 'neg delay'),
            ({'trigger_event': 'inquiry_created', 'conditions': [], 'actions': [{'type': 'notify_admin'}], 'respect_business_hours': True, 'bh_start': 18, 'bh_end': 9}, 'bad bh window'),
            ({'trigger_event': 'inquiry_created', 'conditions': [], 'actions': [{'type': 'notify_admin'}], 'max_retries': 99}, 'excess retries'),
        ):
            with self.assertRaises(ValueError, msg=f'Failed to block {label}'):
                validate_workflow_definition(**bad_kwargs)

    def test_seed_default_workflows_conditions_and_business_hours(self):
        self.assertEqual(seed_default_workflows(), 6)
        # Re-seeding is idempotent
        self.assertEqual(seed_default_workflows(), 0)
        cal_wf = CRMAutomationWorkflow.objects.get(id='wf-consultation-booked')
        self.assertFalse(cal_wf.is_enabled)
        self.assertEqual(cal_wf.requires_integration, 'cal.com')

        # Condition operator coverage
        self.assertTrue(evaluate_conditions([{'field': 'email', 'operator': 'not_empty', 'value': True}], {'email': 'a@b.com'})[0])
        self.assertFalse(evaluate_conditions([{'field': 'email', 'operator': 'not_empty', 'value': True}], {'email': '  '})[0])
        self.assertTrue(evaluate_conditions([{'field': 'service', 'operator': 'contains', 'value': 'AI'}], {'service': 'AI Agents'})[0])
        self.assertTrue(evaluate_conditions([{'field': 'currency', 'operator': 'in', 'value': ['USD', 'GBP']}], {'currency': 'usd'})[0])
        self.assertTrue(evaluate_conditions([{'field': 'currency', 'operator': 'not_in', 'value': ['PKR']}], {'currency': 'USD'})[0])
        self.assertTrue(evaluate_conditions([{'field': 'balance', 'operator': 'gte', 'value': 100}], {'balance': '250.00'})[0])
        self.assertTrue(evaluate_conditions([{'field': 'days_overdue', 'operator': 'lte', 'value': 10}], {'days_overdue': 5})[0])
        self.assertTrue(evaluate_conditions([{'field': 'has_client', 'operator': 'is_set', 'value': True}], {'has_client': False})[0])

        # Business hours scheduling: Saturday 14:00 PKT -> shifts to Monday 09:00 PKT
        tz = timezone.get_current_timezone()
        sat = timezone.make_aware(datetime(2026, 12, 26, 14, 0), tz)  # Saturday
        shifted = compute_scheduled_time(sat, delay_minutes=0, respect_business_hours=True, bh_start=9, bh_end=18, business_days=[0, 1, 2, 3, 4])
        shifted_local = timezone.localtime(shifted, tz)
        self.assertEqual(shifted_local.weekday(), 0)  # Monday
        self.assertEqual(shifted_local.hour, 9)

    def test_dry_run_has_zero_side_effects(self):
        seed_default_workflows()
        wf = CRMAutomationWorkflow.objects.get(id='wf-inquiry-intake')
        before_leads = CRMLead.objects.count()
        before_runs = CRMAutomationRun.objects.count()
        before_notifs = CRMNotification.objects.count()
        before_emails = CRMEmailLog.objects.count()

        self.client.force_authenticate(user=self.admin_user)
        r = self.client.post(f'/api/crm/automations/{wf.id}/dry-run/', {
            'payload': {'name': 'Ghost', 'email': 'ghost@example.test', 'service': 'AI'}
        }, format='json')
        self.assertEqual(r.status_code, status.HTTP_200_OK)
        self.assertTrue(r.data['dry_run'])
        self.assertFalse(r.data['side_effects'])
        self.assertTrue(r.data['conditions_matched'])
        self.assertEqual(CRMLead.objects.count(), before_leads)
        self.assertEqual(CRMAutomationRun.objects.count(), before_runs)
        self.assertEqual(CRMNotification.objects.count(), before_notifs)
        self.assertEqual(CRMEmailLog.objects.count(), before_emails)

    def test_inquiry_proposal_deal_invoice_task_and_loop_guard(self):
        seed_default_workflows()

        # 1. Inquiry created -> creates lead safely & dedupes duplicate event
        inq = Inquiry.objects.create(
            id='inq-auto-1', name='Nadia', email='nadia@acme.test', company='Acme', service='AI Agents', source='Website Form'
        )
        r1 = enqueue_automation_event('inquiry_created', 'inquiry', inq.id, {'email': inq.email, 'name': inq.name, 'ack_already_sent': True})
        r2 = enqueue_automation_event('inquiry_created', 'inquiry', inq.id, {'email': inq.email, 'name': inq.name, 'ack_already_sent': True})
        self.assertEqual(len(r1), 1)
        self.assertEqual(len(r2), 0)  # Duplicate prevented!
        # Loop guard blocks depth >= 1
        self.assertEqual(len(enqueue_automation_event('inquiry_created', 'inquiry', 'inq-loop', {'email': 'a@b.com'}, depth=1)), 0)

        out = process_due_runs()
        self.assertEqual(out['completed'], 1)
        self.assertTrue(CRMLead.objects.filter(source_inquiry=inq).exists())
        self.assertEqual(CRMNotification.objects.filter(recipient=self.admin_user, event_type='new_inquiry', related_id=inq.id).count(), 1)

        # 2. Proposal sent -> schedules follow-up; status change cancels follow-up
        lead_ok = CRMLead.objects.create(id='lead-ok', name='Omar', company='BrightTech', email='omar@bright.test', service='Web Dev')
        deal_ok = CRMDeal.objects.create(id='deal-ok', lead=lead_ok, title='Bright Build', estimated_value='5000.00', currency='USD', stage='Won', owner=self.admin_user)
        prop = CRMProposal.objects.create(id='prop-auto-1', deal=deal_ok, title='AI Quote', status='Sent', recipient_email='client@test.com', total_value='1000.00')
        p_runs = enqueue_automation_event('proposal_sent', 'proposal', prop.id, {'title': prop.title, 'status': 'Sent'})
        self.assertEqual(len(p_runs), 1)
        # Simulate client response changing status -> live stop cancels run!
        prop.status = 'Accepted'
        prop.save(update_fields=['status'])
        executed_p = execute_run(p_runs[0].id)
        self.assertEqual(executed_p.status, 'cancelled')
        self.assertIn('Accepted', executed_p.cancel_reason)

        # 3. Deal won without required deal/client record skips safely
        d_empty_runs = enqueue_automation_event('deal_won', 'deal', 'deal-missing', {'title': 'Missing', 'stage': 'Won'})
        done_empty = execute_run(d_empty_runs[0].id)
        self.assertEqual(done_empty.status, 'completed')
        self.assertEqual(done_empty.action_results[0]['status'], 'skipped')
        self.assertEqual(done_empty.action_results[1]['status'], 'skipped')

        # Deal won WITH required info creates client & onboarding task
        d_ok_runs = enqueue_automation_event('deal_won', 'deal', deal_ok.id, {'title': deal_ok.title, 'stage': 'Won'})
        done_ok = execute_run(d_ok_runs[0].id)
        self.assertEqual(done_ok.status, 'completed')
        deal_ok.refresh_from_db()
        self.assertIsNotNone(deal_ok.client)
        self.assertTrue(CRMTask.objects.filter(client=deal_ok.client, deal=deal_ok).exists())

        # 4. Invoice overdue stops once Paid
        inv = CRMInvoice.objects.create(
            id='inv-auto-1', invoice_number='INV-AUTO-1', client=deal_ok.client,
            issue_date=timezone.localdate() - timedelta(days=20), due_date=timezone.localdate() - timedelta(days=5),
            subtotal=Decimal('500.00'), total=Decimal('500.00'), balance=Decimal('500.00'), status='Overdue',
        )
        i_runs = enqueue_automation_event('invoice_due_overdue', 'invoice', inv.id, {'balance': '500.00', 'status': 'Overdue'})
        inv.status = 'Paid'
        inv.balance = Decimal('0.00')
        inv.save(update_fields=['status', 'balance'])
        self.assertEqual(execute_run(i_runs[0].id).status, 'cancelled')

        # 5. Task approaching deadline notifies assignee
        task = CRMTask.objects.create(
            id='tsk-auto-1', title='Send Contract', due_at=timezone.now() + timedelta(hours=3),
            priority='High', assignee=self.admin_user, status='Pending',
        )
        t_runs = enqueue_automation_event('task_approaching_deadline', 'task', task.id, {'has_assignee': True})
        self.assertEqual(execute_run(t_runs[0].id).status, 'completed')
        self.assertTrue(CRMNotification.objects.filter(recipient=self.admin_user, event_type='approaching_task_deadline', related_id=task.id).exists())

        # 6. Consultation booked workflow is disabled by default -> no run created
        self.assertEqual(len(enqueue_automation_event('consultation_booked', 'consultation', 'c-1', {'email': 'a@b.com'})), 0)

    def test_retries_backoff_dead_letter_disable_and_manual_retry(self):
        wf = CRMAutomationWorkflow.objects.create(
            id='wf-retry-test', name='Email Retry Test', trigger_event='inquiry_created',
            is_enabled=True, conditions=[],
            actions=[{'type': 'send_acknowledgement_email', 'config': {}}],
            delay_minutes=0, max_retries=2,
        )
        inq_fail = Inquiry.objects.create(id='inq-fail-1', name='Bad', email='bad@example.test', service='AI', source='Website Form')
        run = enqueue_automation_event('inquiry_created', 'inquiry', inq_fail.id, {'email': inq_fail.email, 'name': inq_fail.name})[0]

        with override_settings(RESEND_API_KEY='re_test_key', BREVO_API_KEY=''):
            with patch('core.automation_engine.send_crm_email', return_value={
                'accepted': False, 'provider': 'resend', 'status': 'failed',
                'error_message': 'Simulated 502', 'sender': 'noreply@brixellabs.com',
            }):
                r_try1 = execute_run(run.id)
                self.assertEqual(r_try1.status, 'failed')
                self.assertEqual(r_try1.attempt_count, 1)
                self.assertIsNotNone(r_try1.next_attempt_at)

                r_try2 = execute_run(run.id)
                self.assertEqual(r_try2.status, 'dead_letter')
                self.assertEqual(r_try2.attempt_count, 2)
                self.assertTrue(CRMNotification.objects.filter(recipient=self.admin_user, event_type='automation_failure', related_id=run.id).exists())

        # Manual retry by admin with working provider succeeds!
        self.client.force_authenticate(user=self.admin_user)
        with override_settings(RESEND_API_KEY='re_test_key', BREVO_API_KEY=''):
            with patch('core.emails.urllib.request.urlopen', return_value=_FakeHTTPResponse(json.dumps({'id': 'auto-ok-1'}).encode('utf-8'))):
                retry_resp = self.client.post(f'/api/crm/automations/runs/{run.id}/retry/', {'execute_now': True}, format='json')
        self.assertEqual(retry_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(retry_resp.data['status'], 'completed')

        # Disabling workflow skips queued runs
        run2 = enqueue_automation_event('inquiry_created', 'inquiry', 'inq-dis-1', {'email': 'x@example.test'})[0]
        wf.is_enabled = False
        wf.save(update_fields=['is_enabled'])
        self.assertEqual(execute_run(run2.id).status, 'skipped')

        # Management command executes cleanly
        buf = io.StringIO()
        call_command('run_crm_automations', stdout=buf)
        self.assertIn('Automation batch complete', buf.getvalue())

    def test_rbac_admin_only_for_all_automation_endpoints(self):
        seed_default_workflows()
        for user in (None, self.non_staff, self.sales_user, self.delivery_user, self.viewer_user):
            self.client.force_authenticate(user=user)
            expected = (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN) if user is None else (status.HTTP_403_FORBIDDEN,)
            for method, url in (
                ('get', '/api/crm/automations/'),
                ('post', '/api/crm/automations/'),
                ('post', '/api/crm/automations/seed-defaults/'),
                ('post', '/api/crm/automations/run-due/'),
                ('get', '/api/crm/automations/runs/'),
                ('post', '/api/crm/automations/wf-inquiry-intake/dry-run/'),
            ):
                r = getattr(self.client, method)(url, {}, format='json')
                self.assertIn(r.status_code, expected, f'{user} got {r.status_code} on {method.upper()} {url}')

    def test_qa_regressions_bool_strings_email_log_persistence_and_crud(self):
        """Regression tests for QA-discovered defects in Automation Center."""
        # 1. String 'false' vs boolean True must NOT match (previously bool('false') == True!)
        self.assertFalse(evaluate_conditions([{'field': 'has_assignee', 'operator': 'equals', 'value': 'false'}], {'has_assignee': True})[0])
        self.assertTrue(evaluate_conditions([{'field': 'has_assignee', 'operator': 'equals', 'value': 'false'}], {'has_assignee': False})[0])
        self.assertTrue(evaluate_conditions([{'field': 'has_assignee', 'operator': 'not_equals', 'value': 'false'}], {'has_assignee': True})[0])

        # 2. Booleans rejected for int/day fields; nested script keys & invalid due_in_hours rejected
        for bad_kwargs, label in (
            ({'trigger_event': 'inquiry_created', 'conditions': [], 'actions': [{'type': 'notify_admin'}], 'delay_minutes': True}, 'bool delay'),
            ({'trigger_event': 'inquiry_created', 'conditions': [], 'actions': [{'type': 'notify_admin'}], 'max_retries': False}, 'bool max_retries'),
            ({'trigger_event': 'inquiry_created', 'conditions': [], 'actions': [{'type': 'notify_admin'}], 'business_days': [True]}, 'bool business_day'),
            ({'trigger_event': 'inquiry_created', 'conditions': [], 'actions': [{'type': 'notify_admin', 'config': {'nested': {'script': 'alert(1)'}}}]}, 'nested script key'),
            ({'trigger_event': 'proposal_sent', 'conditions': [], 'actions': [{'type': 'schedule_followup_task', 'config': {'due_in_hours': 'abc'}}]}, 'invalid due_in_hours'),
        ):
            with self.assertRaises(ValueError, msg=f'Failed to block {label}'):
                validate_workflow_definition(**bad_kwargs)

        # 3. Failed send_acknowledgement_email MUST persist failed CRMEmailLog (not rolled back!)
        wf = CRMAutomationWorkflow.objects.create(
            id='wf-qa-fail-log', name='Fail Log Persistence', trigger_event='inquiry_created',
            is_enabled=True, conditions=[],
            actions=[{'type': 'send_acknowledgement_email', 'config': {}}],
            delay_minutes=0, max_retries=2,
        )
        inq = Inquiry.objects.create(id='inq-qa-log', name='Ali', email='ali@log.test', service='AI', source='Website Form')
        run = enqueue_automation_event('inquiry_created', 'inquiry', inq.id, {'email': inq.email, 'name': inq.name})[0]
        with override_settings(RESEND_API_KEY='re_test_key', BREVO_API_KEY=''):
            with patch('core.automation_engine.send_crm_email', return_value={
                'accepted': False, 'provider': 'resend', 'status': 'failed',
                'error_message': 'Simulated persistent 502', 'sender': 'noreply@brixellabs.com',
            }):
                res_run = execute_run(run.id)
        self.assertEqual(res_run.status, 'failed')
        self.assertTrue(CRMEmailLog.objects.filter(inquiry=inq, delivery_status='failed', error_message='Simulated persistent 502').exists())

        # 4. Failed send_invoice_reminder also persists failed CRMEmailLog
        cli = CRMClient.objects.create(id='cli-qa-auto', company_name='QA Co', contact_name='Zara', email='zara@qa.test')
        inv = CRMInvoice.objects.create(
            id='inv-qa-auto', invoice_number='INV-QA-AUTO', client=cli,
            issue_date=timezone.localdate() - timedelta(days=20), due_date=timezone.localdate() - timedelta(days=2),
            subtotal=Decimal('200.00'), total=Decimal('200.00'), balance=Decimal('200.00'), status='Overdue',
        )
        wf_inv = CRMAutomationWorkflow.objects.create(
            id='wf-qa-inv', name='Inv Fail Log', trigger_event='invoice_due_overdue',
            is_enabled=True, conditions=[],
            actions=[{'type': 'send_invoice_reminder', 'config': {'send_email': True}}],
            delay_minutes=0, max_retries=2,
        )
        inv_run = enqueue_automation_event('invoice_due_overdue', 'invoice', inv.id, {'balance': '200.00'})[0]
        with override_settings(RESEND_API_KEY='re_test_key', BREVO_API_KEY=''):
            with patch('core.automation_engine.send_crm_email', return_value={
                'accepted': False, 'provider': 'resend', 'status': 'failed',
                'error_message': 'Invoice email 502', 'sender': 'noreply@brixellabs.com',
            }):
                inv_res = execute_run(inv_run.id)
        self.assertEqual(inv_res.status, 'failed')
        self.assertTrue(CRMEmailLog.objects.filter(client=cli, delivery_status='failed', error_message='Invoice email 502').exists())

        # 5. Custom workflow CRUD, system workflow delete protection, dry-run invalid payload, cancel run & RBAC on detail/cancel/retry
        seed_default_workflows()
        self.client.force_authenticate(user=self.admin_user)
        # System workflow cannot be deleted
        self.assertEqual(self.client.delete('/api/crm/automations/wf-inquiry-intake/').status_code, status.HTTP_400_BAD_REQUEST)
        # Dry-run rejects non-object payload
        self.assertEqual(self.client.post('/api/crm/automations/wf-inquiry-intake/dry-run/', {'payload': ['bad']}, format='json').status_code, status.HTTP_400_BAD_REQUEST)
        # Create, edit, and delete custom workflow
        created = self.client.post('/api/crm/automations/', {
            'name': 'Custom Alert', 'trigger_event': 'inquiry_created',
            'conditions': [{'field': 'country', 'operator': 'equals', 'value': 'UK'}],
            'actions': [{'type': 'notify_admin', 'config': {}}],
            'delay_minutes': 15, 'max_retries': 2,
        }, format='json')
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        cw_id = created.data['id']
        self.assertEqual(self.client.patch(f'/api/crm/automations/{cw_id}/', {'is_enabled': False}, format='json').status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.delete(f'/api/crm/automations/{cw_id}/').status_code, status.HTTP_200_OK)
        # Cancel failed run works; non-admin denied on detail/retry/cancel
        cancelled = self.client.post(f'/api/crm/automations/runs/{inv_run.id}/cancel/', {'reason': 'Manual stop'}, format='json')
        self.assertEqual(cancelled.status_code, status.HTTP_200_OK)
        self.assertEqual(cancelled.data['status'], 'cancelled')
        self.client.force_authenticate(user=self.sales_user)
        for m, u in (
            ('get', f'/api/crm/automations/{wf.id}/'),
            ('patch', f'/api/crm/automations/{wf.id}/'),
            ('delete', f'/api/crm/automations/{wf.id}/'),
            ('post', f'/api/crm/automations/runs/{res_run.id}/retry/'),
            ('post', f'/api/crm/automations/runs/{res_run.id}/cancel/'),
        ):
            self.assertEqual(getattr(self.client, m)(u, {}, format='json').status_code, status.HTTP_403_FORBIDDEN)
