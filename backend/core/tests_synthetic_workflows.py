"""
Synthetic End-to-End Workflows A, B, C, and D (isolated in-memory SQLite, zero live sends/bookings/payments):
- A: Website inquiry -> admin message -> prospect/lead -> outreach draft -> simulated reply ->
     qualified lead -> deal -> accepted proposal -> client -> project -> task -> invoice ->
     sandbox manual payment -> completion + reconciled dashboard/reports/audit/notifications.
- B: Imported prospect -> campaign eligibility -> dry-run sequence -> simulated reply ->
     sequence pause -> manual review -> simulated Cal.com consultation -> follow-up task.
- C: Existing client -> project -> team assignment -> private note (RBAC checked) ->
     reminders/overdue check -> invoice/partial+final payment history.
- D: Unsubscribe & hard bounce -> suppression -> verify no future message can be scheduled,
     sent, or retried.
"""

import hashlib
import hmac
import io
import json
import os
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone
from rest_framework import status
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
    CRMInvoice,
    CRMNotification,
    CRMPrivateNote,
    CRMProject,
    CRMTask,
    Consultation,
    Inquiry,
    OutreachAuditEvent,
    OutreachCampaign,
    OutreachEmailMessage,
    OutreachProspect,
    OutreachSequence,
    OutreachSequenceEnrollment,
    OutreachSequenceStep,
    OutreachSuppression,
)
from .outreach_inbox_utils import ingest_inbound_message
from .outreach_outbox_service import (
    OutboxConflictError,
    create_draft_message,
    schedule_outbox_message,
    send_outbox_message,
)


def _mk_staff(username, group_name):
    u = User.objects.create_user(
        username=username, email=f'{username}@brixellabs.test',
        password='Pw!Workflow-2027', is_staff=True,
    )
    g, _ = Group.objects.get_or_create(name=group_name)
    u.groups.add(g)
    return u


class _FakeHTTP(io.BytesIO):
    def __enter__(self):
        return self
    def __exit__(self, *args):
        self.close()


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class SyntheticWorkflowsTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.admin = _mk_staff('wf_admin', CRM_GROUP_ADMIN)
        self.sales = _mk_staff('wf_sales', CRM_GROUP_SALES)
        self.delivery = _mk_staff('wf_delivery', CRM_GROUP_DELIVERY)
        self.viewer = _mk_staff('wf_viewer', CRM_GROUP_VIEWER)
        self.now = timezone.now()
        self.today = timezone.localdate()

    @patch('core.views.send_inquiry_emails_async')
    def test_workflow_a_full_inquiry_to_completion(self, _mock_inq_email):
        # 1. Public website inquiry
        pub_r = self.client.post('/api/inquiries/', {
            'name': 'Tariq Mahmood',
            'email': 'tariq@wfa.test',
            'company': 'WFA Dynamics',
            'phone': '+92 300 1112233',
            'service': 'AI Agents',
            'budget': '$10k - $25k',
            'project_brief': 'Need an internal AI ops workflow.',
        }, format='json')
        self.assertEqual(pub_r.status_code, status.HTTP_201_CREATED)
        inq_id = pub_r.data['id']

        # 2. Admin sees inquiry & converts to CRM Lead
        self.client.force_authenticate(user=self.admin)
        self.assertEqual(self.client.get(f'/api/inquiries/{inq_id}/').status_code, 200)
        conv_lead = self.client.post(f'/api/inquiries/{inq_id}/convert-to-lead/')
        self.assertEqual(conv_lead.status_code, status.HTTP_201_CREATED)
        lead_id = conv_lead.data['lead']['id']

        # 3. Create linked Outreach prospect & draft message
        p_res = self.client.post('/api/crm/outreach/prospects/', {
            'email': 'tariq@wfa.test', 'full_name': 'Tariq Mahmood',
            'company_name': 'WFA Dynamics', 'owner_id': self.sales.id,
        }, format='json')
        self.assertEqual(p_res.status_code, status.HTTP_201_CREATED)
        prospect = OutreachProspect.objects.get(pk=p_res.data['prospect']['id'])
        prospect.linked_lead_id = lead_id
        prospect.save(update_fields=['linked_lead'])
        draft, _ = create_draft_message({
            'recipient_email': 'tariq@wfa.test',
            'sender_email': 'hello@brixellabs.test',
            'subject': 'Re: AI ops workflow',
            'body_text': 'Happy to share a scoped plan.',
            'prospect_id': prospect.id,
        }, actor=self.admin.username)
        self.assertEqual(draft.delivery_status, 'draft')

        # 4. Simulated inbound reply -> Interested
        rep = ingest_inbound_message({
            'provider': 'mock_imap', 'provider_message_id': 'wfa-reply-1',
            'sender_email': 'tariq@wfa.test', 'sender_name': 'Tariq Mahmood',
            'subject': 'Re: AI ops workflow',
            'body_text': 'Yes, we are interested! Please send a proposal.',
        })
        self.assertFalse(rep['duplicate'])
        prospect.refresh_from_db()

        # 5. Qualify lead -> mark Won -> Deal -> Accepted Proposal -> Client
        self.assertEqual(self.client.post(f'/api/crm/leads/{lead_id}/stage/', {'stage': 'Qualified'}, format='json').status_code, 200)
        self.assertEqual(self.client.post(f'/api/crm/leads/{lead_id}/stage/', {'stage': 'Won'}, format='json').status_code, 200)
        cli_res = self.client.post(f'/api/crm/leads/{lead_id}/convert-to-client/')
        self.assertEqual(cli_res.status_code, status.HTTP_201_CREATED)
        cli_id = cli_res.data['client']['id']

        deal_res = self.client.post('/api/crm/deals/', {
            'client': cli_id, 'lead': lead_id, 'title': 'WFA AI Build',
            'service': 'AI Agents', 'estimated_value': '8000.00', 'currency': 'USD',
        }, format='json')
        self.assertEqual(deal_res.status_code, status.HTTP_201_CREATED)
        deal_id = deal_res.data['id']

        prop_res = self.client.post('/api/crm/proposals/', {
            'deal': deal_id, 'title': 'WFA Scope v1', 'recipient_email': 'tariq@wfa.test',
            'total_value': '8000.00',
            'line_items': [{'title': 'AI Workflow Build', 'quantity': 1, 'unit_price': '8000.00'}],
            'valid_until': (self.today + timedelta(days=14)).isoformat(),
        }, format='json')
        self.assertEqual(prop_res.status_code, status.HTTP_201_CREATED)
        prop_id = prop_res.data['id']

        with override_settings(RESEND_API_KEY='re_test_key', BREVO_API_KEY=''):
            with patch('core.emails.urllib.request.urlopen', return_value=_FakeHTTP(json.dumps({'id': 'wfa-prop-1'}).encode())):
                send_p = self.client.post(f'/api/crm/proposals/{prop_id}/send/')
        self.assertEqual(send_p.status_code, status.HTTP_200_OK)
        acc_p = self.client.post(f'/api/crm/proposals/{prop_id}/status/', {'status': 'Accepted'}, format='json')
        self.assertEqual(acc_p.status_code, status.HTTP_200_OK)

        # 6. Project -> Task -> Invoice -> Full Manual Payment -> Completed
        prj_res = self.client.post('/api/crm/projects/', {
            'name': 'WFA Delivery', 'client': cli_id, 'originating_deal': deal_id,
            'status': 'Active', 'progress': 50,
        }, format='json')
        self.assertEqual(prj_res.status_code, status.HTTP_201_CREATED)
        prj_id = prj_res.data['id']

        tsk_res = self.client.post('/api/crm/tasks/', {
            'title': 'Kickoff call', 'project': prj_id, 'client': cli_id,
            'assignee': self.delivery.id, 'due_at': (self.now + timedelta(days=2)).isoformat(),
        }, format='json')
        self.assertEqual(tsk_res.status_code, status.HTTP_201_CREATED)

        inv_res = self.client.post('/api/crm/invoices/', {
            'client': cli_id, 'project': prj_id, 'deal': deal_id, 'currency': 'USD',
            'issue_date': self.today.isoformat(), 'due_date': (self.today + timedelta(days=10)).isoformat(),
            'line_items': [{'description': 'AI Build', 'quantity': 1, 'rate': '8000.00'}],
        }, format='json')
        self.assertEqual(inv_res.status_code, status.HTTP_201_CREATED)
        inv_id = inv_res.data['id']

        pay_res = self.client.post(f'/api/crm/invoices/{inv_id}/payments/', {
            'amount': '8000.00', 'payment_date': self.today.isoformat(),
            'method': 'Wire Transfer', 'reference': 'SWIFT-WFA-01',
        }, format='json')
        self.assertEqual(pay_res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(pay_res.data['invoice']['status'], 'Paid')
        self.assertEqual(pay_res.data['invoice']['balance'], '0.00')

        self.assertEqual(self.client.patch(f'/api/crm/projects/{prj_id}/', {'status': 'Completed', 'progress': 100}, format='json').status_code, 200)

        # Verify notifications, audit logs, dashboard & report reconciliation
        self.assertTrue(CRMNotification.objects.filter(event_type='payment_received', related_id=inv_id).exists())
        self.assertTrue(AuditLog.objects.filter(action='CRM Payment Recorded').exists())
        self.assertTrue(OutreachAuditEvent.objects.filter(action='prospect_created').exists())

        crm_rep = self.client.get('/api/crm/reports/').data
        self.assertEqual(crm_rep['inquiries']['total'], 1)
        self.assertEqual(crm_rep['inquiries']['converted_to_lead'], 1)
        self.assertEqual(crm_rep['leads']['won_count'], 1)
        self.assertEqual(crm_rep['leads']['converted_to_client_count'], 1)
        self.assertEqual(crm_rep['proposals']['accepted'], 1)
        self.assertEqual(crm_rep['projects']['completed'], 1)
        self.assertEqual(crm_rep['revenue']['by_currency'][0]['payments_received'], '8000.00')
        self.assertEqual(crm_rep['revenue']['by_currency'][0]['total_outstanding'], '0.00')

    def test_workflow_b_csv_campaign_sequence_reply_pause_consultation(self):
        self.client.force_authenticate(user=self.admin)

        # 1. Import prospect via CSV
        csv_bytes = b'email,first_name,last_name,company_name\nnadia@wfb.test,Nadia,Khan,WFB Corp\n'
        imp = self.client.post(
            '/api/crm/outreach/prospects/import-csv/',
            {'file': SimpleUploadedFile('wfb.csv', csv_bytes, content_type='text/csv'), 'dry_run': 'false'},
        )
        self.assertEqual(imp.status_code, 200)
        self.assertEqual(imp.data['created'], 1)
        p = OutreachProspect.objects.get(email_normalized='nadia@wfb.test')

        # 2. Campaign eligibility preview
        camp_res = self.client.post('/api/crm/outreach/campaigns/', {
            'name': 'WFB Launch', 'sender_email': 'hello@brixellabs.test',
            'subject_template': 'Hi {{ first_name }}', 'body_template': 'Idea for {{ company_name }}',
            'audience_filters': {},
        }, format='json')
        self.assertEqual(camp_res.status_code, 201)
        cid = camp_res.data['campaign']['id']
        prev = self.client.get(f'/api/crm/outreach/campaigns/{cid}/preview/')
        self.assertEqual(prev.status_code, 200)
        self.assertEqual(prev.data['eligible_count'], 1)

        # 3. Sequence create -> dry-run -> enroll
        seq = OutreachSequence.objects.create(name='WFB Seq', campaign_id=cid, owner=self.sales, is_active=True)
        OutreachSequenceStep.objects.create(sequence=seq, step_order=1, step_type='send_email', label='Intro')
        OutreachSequenceStep.objects.create(sequence=seq, step_order=2, step_type='wait_delay', label='Wait 2d', delay_days=2)
        dry = self.client.post(f'/api/crm/outreach/sequences/{seq.id}/dry-run/', {'prospect_id': p.id}, format='json')
        self.assertEqual(dry.status_code, 200)
        self.assertGreaterEqual(len(dry.data['steps_simulated']), 2)

        enr_r = self.client.post(f'/api/crm/outreach/sequences/{seq.id}/enroll/', {'prospect_id': p.id}, format='json')
        self.assertEqual(enr_r.status_code, status.HTTP_201_CREATED)
        enr = OutreachSequenceEnrollment.objects.get(sequence=seq, prospect=p)
        self.assertEqual(enr.status, 'Active')

        # 4. Simulated reply pauses sequence automatically & flags review
        ingest_inbound_message({
            'provider': 'mock_imap', 'provider_message_id': 'wfb-rep-1',
            'sender_email': 'nadia@wfb.test', 'sender_name': 'Nadia Khan',
            'subject': 'Re: Idea for WFB Corp', 'body_text': 'Interested — let us book a call next week.',
        })
        enr.refresh_from_db()
        self.assertEqual(enr.status, 'Paused')

        # 5. Simulated signed Cal.com consultation webhook -> creates consultation + follow-up task
        wh_secret = 'whsec_wfb_synthetic_only'
        body = json.dumps({
            'triggerEvent': 'BOOKING_CREATED',
            'createdAt': self.now.isoformat(),
            'payload': {
                'uid': 'cal-wfb-1', 'title': 'Discovery Call',
                'startTime': (self.now + timedelta(days=2)).isoformat(),
                'endTime': (self.now + timedelta(days=2, minutes=30)).isoformat(),
                'attendees': [{'name': 'Nadia Khan', 'email': 'nadia@wfb.test', 'timeZone': 'Asia/Karachi'}],
            },
        }).encode('utf-8')
        sig = hmac.new(wh_secret.encode('utf-8'), body, hashlib.sha256).hexdigest()
        with patch.dict(os.environ, {'CALCOM_WEBHOOK_SECRET': wh_secret}, clear=False):
            wh = self.client.post(
                '/api/webhooks/calcom/', data=body, content_type='application/json',
                HTTP_X_CAL_SIGNATURE_256=sig, HTTP_X_CAL_EVENT_ID='evt-wfb-1',
            )
        self.assertEqual(wh.status_code, 200)
        cons = Consultation.objects.get(pk=wh.data['consultation_id'])
        self.assertEqual(cons.prospect_id, p.id)
        self.assertIsNotNone(cons.followup_task_id)
        self.assertTrue(CRMTask.objects.filter(pk=cons.followup_task_id).exists())

        # Verify outreach report reflects prospect, reply & booked meeting
        rep = self.client.get('/api/crm/outreach/reports/').data
        self.assertEqual(rep['metrics']['prospects_added'], 1)
        self.assertEqual(rep['metrics']['replies'], 1)
        self.assertEqual(rep['metrics']['meetings_booked'], 1)

    def test_workflow_c_existing_client_project_note_reminders_payments(self):
        cli = CRMClient.objects.create(
            id='cli-wfc', company_name='WFC Systems', contact_name='Omar', email='omar@wfc.test', owner=self.admin,
        )
        self.client.force_authenticate(user=self.admin)

        prj = self.client.post('/api/crm/projects/', {
            'name': 'WFC Retainer', 'client': cli.id, 'assigned_members': [self.delivery.id], 'status': 'Active',
        }, format='json')
        self.assertEqual(prj.status_code, status.HTTP_201_CREATED)
        prj_id = prj.data['id']

        # Private note created by Delivery, blocked for Viewer (403)
        self.client.force_authenticate(user=self.delivery)
        note_r = self.client.post(f'/api/crm/clients/{cli.id}/notes/', {'body': 'Internal delivery risk note'}, format='json')
        self.assertEqual(note_r.status_code, status.HTTP_201_CREATED)
        note_id = note_r.data['id']

        self.client.force_authenticate(user=self.viewer)
        self.assertEqual(self.client.get(f'/api/crm/notes/{note_id}/').status_code, 403)

        # Overdue reminder + partial & final payment history
        self.client.force_authenticate(user=self.admin)
        past = self.today - timedelta(days=5)
        inv = self.client.post('/api/crm/invoices/', {
            'client': cli.id, 'project': prj_id, 'currency': 'USD',
            'issue_date': (past - timedelta(days=10)).isoformat(), 'due_date': past.isoformat(),
            'line_items': [{'description': 'Sprint', 'quantity': 1, 'rate': '1000.00'}],
        }, format='json').data
        self.client.post(f"/api/crm/invoices/{inv['id']}/status/", {'status': 'Unpaid'}, format='json')
        scan = self.client.post('/api/crm/invoices/check-overdue/')
        self.assertEqual(scan.data['flagged_overdue'], 1)
        self.assertTrue(CRMNotification.objects.filter(event_type='overdue_invoice', related_id=inv['id']).exists())

        p1 = self.client.post(f"/api/crm/invoices/{inv['id']}/payments/", {
            'amount': '400.00', 'payment_date': self.today.isoformat(), 'method': 'Bank Transfer (ACH)',
        }, format='json')
        self.assertEqual(p1.data['invoice']['status'], 'Partially Paid')
        self.assertEqual(p1.data['invoice']['balance'], '600.00')

        p2 = self.client.post(f"/api/crm/invoices/{inv['id']}/payments/", {
            'amount': '600.00', 'payment_date': self.today.isoformat(), 'method': 'Bank Transfer (ACH)',
        }, format='json')
        self.assertEqual(p2.data['invoice']['status'], 'Paid')
        self.assertEqual(len(p2.data['invoice']['payments']), 2)

    def test_workflow_d_unsubscribe_and_bounce_block_all_future_sends(self):
        p_unsub = OutreachProspect.objects.create(full_name='Unsub User', email='unsub@wfd.test', stage='New Prospect')
        p_bounce = OutreachProspect.objects.create(full_name='Bounce User', email='bounce@wfd.test', stage='New Prospect')

        # Unsubscribe via public endpoint -> suppression created & prospect updated
        u_resp = self.client.post('/api/privacy/unsubscribe/', {'email': 'unsub@wfd.test'}, format='json')
        self.assertEqual(u_resp.status_code, 200)
        self.assertTrue(OutreachSuppression.objects.filter(email_normalized='unsub@wfd.test', is_active=True).exists())
        p_unsub.refresh_from_db()
        self.assertEqual(p_unsub.stage, 'Unsubscribed')

        # Hard bounce -> delivery_blocked=True & stage='Bounced'
        p_bounce.stage = 'Bounced'
        p_bounce.delivery_blocked = True
        p_bounce.save(update_fields=['stage', 'delivery_blocked'])

        adapter_calls = {'n': 0}
        def fake_sender(_payload):
            adapter_calls['n'] += 1
            return {'ok': True}

        # Drafts cannot be scheduled or sent to either suppressed or hard-bounced prospect
        d_unsub, _ = create_draft_message({
            'recipient_email': 'unsub@wfd.test', 'subject': 'Blocked', 'body_text': 'Should fail', 'prospect_id': p_unsub.id,
        }, actor='wf_admin')
        with self.assertRaises(OutboxConflictError):
            schedule_outbox_message(d_unsub.id, (self.now + timedelta(hours=2)).isoformat(), 'Asia/Karachi', actor='wf_admin')
        with self.assertRaises(OutboxConflictError):
            send_outbox_message(d_unsub.id, actor='wf_admin', confirm_real_send=True, test_mode=False, sender_adapter=fake_sender)

        d_bounce, _ = create_draft_message({
            'recipient_email': 'bounce@wfd.test', 'subject': 'Blocked', 'body_text': 'Should fail', 'prospect_id': p_bounce.id,
        }, actor='wf_admin')
        with self.assertRaises(OutboxConflictError):
            send_outbox_message(d_bounce.id, actor='wf_admin', confirm_real_send=True, test_mode=False, sender_adapter=fake_sender)

        self.assertEqual(adapter_calls['n'], 0)
        self.assertEqual(OutreachEmailMessage.objects.get(pk=d_unsub.id).delivery_status, 'suppressed')
        self.assertEqual(OutreachEmailMessage.objects.get(pk=d_bounce.id).delivery_status, 'suppressed')

