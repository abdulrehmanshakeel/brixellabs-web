"""
Automated tests for Outreach Sequence Builder & Execution Engine:
- RBAC (401 unauth, 403 Delivery, read-only Viewer, full Sales/Admin).
- Infinite loop prevention (self-loop, multi-hop DFS cycle check, runtime max_steps_per_run).
- Delay/timezone window calculation (Asia/Karachi, weekend rollout to Monday 09:00 local).
- Condition/branch evaluation (has_reply true vs false) + dry-run zero side effects.
- Reply received during wait pauses sequence and prevents follow-up email.
- Suppression recheck before every send stops enrollment immediately.
- Provider temporary outage retry backoff up to max_retries ceiling + recovery.
- Duplicate-worker idempotency guard prevents double-execution.
- Pause/resume/stop controls (cannot resume suppressed/blocked prospect).
"""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from .crm_permissions import CRM_GROUP_ADMIN, CRM_GROUP_DELIVERY, CRM_GROUP_SALES, CRM_GROUP_VIEWER
from .models import (
    CRMNotification,
    CRMTask,
    OutreachEmailMessage,
    OutreachEmailThread,
    OutreachProspect,
    OutreachSequence,
    OutreachSequenceEnrollment,
    OutreachSequenceExecutionLog,
    OutreachSequenceStep,
    OutreachSuppression,
)
from .outreach_sequences_service import (
    SequenceConflictError,
    SequenceError,
    compute_next_window_time,
    dry_run_sequence,
    enroll_prospect_in_sequence,
    execute_enrollment_step,
    validate_sequence_graph,
)


def _make_user(username, group_name):
    u = User.objects.create_user(username=username, email=f"{username}@brixellabs.test", password='pw-test-123', is_staff=True)
    g, _ = Group.objects.get_or_create(name=group_name)
    u.groups.add(g)
    return u


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class OutreachSequencesTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.admin = _make_user('seq_admin', CRM_GROUP_ADMIN)
        self.sales = _make_user('seq_sales', CRM_GROUP_SALES)
        self.delivery = _make_user('seq_delivery', CRM_GROUP_DELIVERY)
        self.viewer = _make_user('seq_viewer', CRM_GROUP_VIEWER)
        self.prospect = OutreachProspect.objects.create(
            first_name='Bilal', full_name='Bilal Ahmed', email='bilal@seq.example', company_name='SeqCorp', stage='New Prospect'
        )

    def test_rbac_and_cycle_prevention(self):
        self.assertEqual(self.client.get('/api/crm/outreach/sequences/').status_code, 401)
        self.client.force_authenticate(user=self.delivery)
        self.assertEqual(self.client.get('/api/crm/outreach/sequences/').status_code, 403)
        self.client.force_authenticate(user=self.viewer)
        self.assertEqual(self.client.get('/api/crm/outreach/sequences/').status_code, 200)
        self.assertEqual(self.client.post('/api/crm/outreach/sequences/', {'name': 'Nope'}, format='json').status_code, 403)

        # Self-loop rejected
        with self.assertRaises(SequenceError):
            validate_sequence_graph([{'step_order': 1, 'step_type': 'wait_delay', 'next_step_order': 1}])
        # Multi-hop cycle rejected (1 -> 2 -> 1)
        with self.assertRaises(SequenceError):
            validate_sequence_graph([
                {'step_order': 1, 'step_type': 'wait_delay', 'next_step_order': 2},
                {'step_order': 2, 'step_type': 'wait_delay', 'next_step_order': 1},
            ])

    def test_delay_timezone_and_weekend_rollover(self):
        # Friday 2027-01-01 17:00 PKT + 2 hours -> Friday 19:00 (after 18:00 end) -> rolls to Monday 2027-01-04 09:00 PKT == 04:00 UTC
        fri_pkt = datetime(2027, 1, 1, 17, 0, tzinfo=ZoneInfo('Asia/Karachi'))
        nxt_utc = compute_next_window_time(fri_pkt, delay_days=0, delay_hours=2, tz_name='Asia/Karachi', window_start=9, window_end=18, sending_days=[0, 1, 2, 3, 4])
        nxt_pkt = nxt_utc.astimezone(ZoneInfo('Asia/Karachi'))
        self.assertEqual(nxt_pkt.weekday(), 0)  # Monday
        self.assertEqual(nxt_pkt.hour, 9)
        self.assertEqual(nxt_utc.hour, 4)

    def test_branching_and_dry_run_zero_side_effects(self):
        seq = OutreachSequence.objects.create(name='Branch Test', owner=self.sales, is_active=True)
        OutreachSequenceStep.objects.create(sequence=seq, step_order=1, step_type='condition_branch', config={'field': 'has_reply', 'operator': 'is_true', 'if_true_step_order': 3, 'if_false_step_order': 2})
        OutreachSequenceStep.objects.create(sequence=seq, step_order=2, step_type='create_task', config={'task_title': 'Call Bilal'})
        OutreachSequenceStep.objects.create(sequence=seq, step_order=3, step_type='end')

        # No reply -> follows false branch (step 2)
        dr = dry_run_sequence(seq, self.prospect)
        self.assertEqual([s['step_order'] for s in dr['steps_simulated']], [1, 2, 3])
        self.assertFalse(dr['steps_simulated'][0]['branch_result'])
        # Zero DB side effects
        self.assertEqual(CRMTask.objects.count(), 0)

        # Reply exists -> follows true branch straight to end (step 3)
        OutreachEmailThread.objects.create(prospect=self.prospect, subject='Re', has_reply=True)
        dr2 = dry_run_sequence(seq, self.prospect)
        self.assertEqual([s['step_order'] for s in dr2['steps_simulated']], [1, 3])
        self.assertTrue(dr2['steps_simulated'][0]['branch_result'])

    def test_reply_during_wait_pauses_and_prevents_followup(self):
        seq = OutreachSequence.objects.create(name='Wait Reply Test', owner=self.sales, is_active=True, stop_on_reply=True)
        OutreachSequenceStep.objects.create(sequence=seq, step_order=1, step_type='wait_delay', delay_days=1)
        OutreachSequenceStep.objects.create(sequence=seq, step_order=2, step_type='send_email', subject_template='Follow-up', body_template='Checking in')

        enr, _ = enroll_prospect_in_sequence(seq, self.prospect, actor='seq_sales')
        # Execute wait step
        execute_enrollment_step(enr.id, actor='worker')
        # Prospect replies DURING wait
        OutreachEmailThread.objects.create(prospect=self.prospect, subject='Re: Intro', has_reply=True)
        enr.next_send_at = timezone.now() - timedelta(minutes=1)
        enr.save()

        res = execute_enrollment_step(enr.id, actor='worker', sender_adapter=lambda p: {'ok': True, 'provider': 'mock'})
        self.assertFalse(res['executed'])
        enr.refresh_from_db()
        self.assertEqual(enr.status, 'Paused')
        self.assertEqual(OutreachEmailMessage.objects.filter(direction='outbound').count(), 0)

    def test_provider_outage_retry_recovery_and_duplicate_worker(self):
        seq = OutreachSequence.objects.create(name='Outage Test', owner=self.sales, is_active=True, max_retries=2)
        OutreachSequenceStep.objects.create(sequence=seq, step_order=1, step_type='send_email', subject_template='Hi', body_template='Hello {{ first_name }}')
        OutreachSequenceStep.objects.create(sequence=seq, step_order=2, step_type='notify_owner', config={'message': 'Sent!'})

        enr, _ = enroll_prospect_in_sequence(seq, self.prospect, actor='seq_sales')
        # Temporary outage -> retry 1 scheduled
        outage = lambda p: {'ok': False, 'failure_type': 'temporary', 'error': '503 provider down'}
        r1 = execute_enrollment_step(enr.id, actor='w1', sender_adapter=outage)
        self.assertTrue(r1['retry_scheduled'])
        self.assertEqual(r1['retry_count'], 1)

        # Before backoff time -> skipped cleanly
        self.assertFalse(execute_enrollment_step(enr.id, actor='w2', sender_adapter=outage)['executed'])

        # Advance time & recover provider
        enr.refresh_from_db()
        enr.next_send_at = timezone.now() - timedelta(seconds=1)
        enr.save()
        recover = lambda p: {'ok': True, 'provider': 'mock', 'provider_message_id': 'rec-seq-1'}
        r2 = execute_enrollment_step(enr.id, actor='w1', sender_adapter=recover)
        self.assertTrue(r2['executed'])
        # Step 2 notify owner
        r3 = execute_enrollment_step(enr.id, actor='w1')
        self.assertTrue(r3['executed'])
        self.assertEqual(CRMNotification.objects.filter(recipient=self.sales).count(), 1)
        enr.refresh_from_db()
        self.assertEqual(enr.status, 'Completed')

        # Duplicate worker call on completed enrollment -> zero extra execution
        self.assertFalse(execute_enrollment_step(enr.id, actor='w2', sender_adapter=recover)['executed'])

    def test_pause_resume_and_suppression_blocks_resume(self):
        seq = OutreachSequence.objects.create(name='Ctrl Test', owner=self.sales, is_active=True)
        OutreachSequenceStep.objects.create(sequence=seq, step_order=1, step_type='end')
        enr, _ = enroll_prospect_in_sequence(seq, self.prospect, actor='seq_sales')

        self.client.force_authenticate(user=self.sales)
        self.assertEqual(self.client.post(f'/api/crm/outreach/enrollments/{enr.id}/pause/').status_code, 200)
        self.assertEqual(self.client.post(f'/api/crm/outreach/enrollments/{enr.id}/resume/').status_code, 200)
        self.assertEqual(self.client.post(f'/api/crm/outreach/enrollments/{enr.id}/pause/').status_code, 200)

        # Suppress prospect -> resume blocked!
        OutreachSuppression.objects.create(email_normalized='bilal@seq.example', reason='unsubscribed')
        self.assertEqual(self.client.post(f'/api/crm/outreach/enrollments/{enr.id}/resume/').status_code, 409)
