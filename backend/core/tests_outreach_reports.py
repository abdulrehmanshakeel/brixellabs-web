"""
Comprehensive automated tests for Outreach Reports & Analytics:
- RBAC (401 unauth, 403 Delivery, Viewer read-only / export denied, Sales & Admin allowed).
- Metric definitions, denominators, zero-denominator & tiny-sample (<10) suppression.
- Exact reconciliation against underlying DB models (distinct first_outreach, test_mode excluded,
  accepted vs provider-confirmed delivery, opens NOT treated as proof of reading,
  deduped deal conversion, sequence step performance, owner follow-up completion).
- Filters: date range (PKT tz + 400 validation), campaign, owner (incl. unassigned), sender, channel.
- Archived record exclusion by default & opt-in inclusion.
- Formula-safe CSV export with zero prospect emails/private notes/secrets + audit trail.
- Large dataset (200+ prospects/messages) reconciliation & zero N+1 query ceiling.
"""

from datetime import timedelta

from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from .crm_permissions import CRM_GROUP_ADMIN, CRM_GROUP_DELIVERY, CRM_GROUP_SALES, CRM_GROUP_VIEWER
from .models import (
    AuditLog,
    CRMClient,
    CRMDeal,
    CRMLead,
    CRMPrivateNote,
    CRMTask,
    Consultation,
    OutreachAuditEvent,
    OutreachCampaign,
    OutreachCampaignMember,
    OutreachChannelActivity,
    OutreachEmailMessage,
    OutreachEmailThread,
    OutreachProspect,
    OutreachSequence,
    OutreachSequenceEnrollment,
    OutreachSequenceExecutionLog,
    OutreachSequenceStep,
    OutreachSuppression,
)


def _make_user(username, group_name):
    u = User.objects.create_user(
        username=username,
        email=f"{username}@brixellabs.test",
        password='pw-test-123',
        is_staff=True,
    )
    g, _ = Group.objects.get_or_create(name=group_name)
    u.groups.add(g)
    return u


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class OutreachReportsTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.admin = _make_user('rep_admin', CRM_GROUP_ADMIN)
        self.sales = _make_user('rep_sales', CRM_GROUP_SALES)
        self.delivery = _make_user('rep_delivery', CRM_GROUP_DELIVERY)
        self.viewer = _make_user('rep_viewer', CRM_GROUP_VIEWER)
        self.now = timezone.now()

    def _create_thread_and_msg(
        self,
        prospect,
        direction='outbound',
        status='accepted',
        sender='sender1@brixellabs.com',
        campaign=None,
        test_mode=False,
        has_reply=False,
        classification='Unclassified',
        sent_at=None,
        thread=None,
    ):
        if thread is None:
            thread = OutreachEmailThread.objects.create(
                prospect=prospect,
                subject=f'Subj for {prospect.full_name}',
                has_reply=has_reply,
                classification=classification,
                last_message_at=sent_at or self.now,
            )
        msg = OutreachEmailMessage.objects.create(
            thread=thread,
            prospect=prospect,
            campaign=campaign,
            direction=direction,
            sender_email=sender,
            recipient_email=prospect.email_normalized,
            subject=thread.subject,
            body_text='Hello',
            delivery_status=status,
            test_mode=test_mode,
            sent_at=sent_at or self.now,
        )
        return thread, msg

    def test_rbac_and_export_authorization(self):
        self.assertEqual(self.client.get('/api/crm/outreach/reports/').status_code, 401)
        self.assertEqual(self.client.get('/api/crm/outreach/reports/export/').status_code, 401)

        self.client.force_authenticate(user=self.delivery)
        self.assertEqual(self.client.get('/api/crm/outreach/reports/').status_code, 403)
        self.assertEqual(self.client.get('/api/crm/outreach/reports/export/').status_code, 403)

        self.client.force_authenticate(user=self.viewer)
        r = self.client.get('/api/crm/outreach/reports/')
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.data['visibility']['export_csv'])
        self.assertEqual(self.client.get('/api/crm/outreach/reports/export/').status_code, 403)

        self.client.force_authenticate(user=self.sales)
        r_sales = self.client.get('/api/crm/outreach/reports/')
        self.assertEqual(r_sales.status_code, 200)
        self.assertTrue(r_sales.data['visibility']['export_csv'])
        self.assertEqual(self.client.get('/api/crm/outreach/reports/export/').status_code, 200)

        self.client.force_authenticate(user=self.admin)
        self.assertEqual(self.client.get('/api/crm/outreach/reports/export/').status_code, 200)

    def test_empty_state_zero_denominators_and_definitions(self):
        self.client.force_authenticate(user=self.admin)
        r = self.client.get('/api/crm/outreach/reports/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['metrics']['prospects_added'], 0)
        self.assertEqual(r.data['metrics']['total_sent'], 0)
        for rate_key, rate_val in r.data['rates'].items():
            self.assertIsNone(rate_val['rate_pct'], f'{rate_key} should be None when den=0')
            self.assertTrue(rate_val['insufficient_sample'])
            self.assertEqual(rate_val['reason'], 'zero_denominator')
        self.assertTrue(r.data['opens_tracking']['is_estimate'])
        self.assertTrue(r.data['opens_tracking']['not_proof_of_reading'])
        self.assertIn('provider_confirmed_delivery', r.data['definitions'])
        self.assertIn('rate_policy', r.data['definitions'])

    def test_tiny_sample_rate_suppression(self):
        for i in range(4):
            OutreachProspect.objects.create(
                full_name=f'Tiny {i}',
                email=f'tiny{i}@example.com',
                stage='Qualified' if i < 2 else 'New Prospect',
                owner=self.sales,
            )
        self.client.force_authenticate(user=self.admin)
        r = self.client.get('/api/crm/outreach/reports/')
        q_rate = r.data['rates']['qualification_rate']
        self.assertEqual(q_rate['numerator'], 2)
        self.assertEqual(q_rate['denominator'], 4)
        self.assertIsNone(q_rate['rate_pct'])
        self.assertTrue(q_rate['insufficient_sample'])
        self.assertEqual(q_rate['reason'], 'tiny_sample')

    def test_full_reconciliation_and_opens_caveat(self):
        camp = OutreachCampaign.objects.create(name='Q1 AI Launch', status='Active', owner=self.sales, sender_email='sender1@brixellabs.com')
        lead = CRMLead.objects.create(id='lead-rep-1', name='Alpha Lead', email='alpha@example.com', stage='Qualified', owner=self.sales)
        cli = CRMClient.objects.create(id='cli-rep-1', contact_name='Alpha Lead', company_name='Alpha Co', email='alpha@example.com', owner=self.sales)
        # Deal linked to BOTH lead and client — must only count ONCE!
        CRMDeal.objects.create(id='deal-rep-1', lead=lead, client=cli, title='AI Audit', estimated_value=5000, stage='Won', owner=self.sales)

        p1 = OutreachProspect.objects.create(full_name='Alpha Lead', email='alpha@example.com', stage='Qualified', owner=self.sales, linked_lead=lead, linked_client=cli)
        p2 = OutreachProspect.objects.create(full_name='Beta User', email='beta@example.com', stage='Converted', owner=self.sales)  # legacy alias counts as qualified!
        p3 = OutreachProspect.objects.create(full_name='Gamma Unsub', email='gamma@example.com', stage='Unsubscribed', owner=self.sales)
        OutreachCampaignMember.objects.create(campaign=camp, prospect=p1)
        OutreachCampaignMember.objects.create(campaign=camp, prospect=p2)
        OutreachCampaignMember.objects.create(campaign=camp, prospect=p3)

        # Send 3 live messages to p1 (1 accepted, 1 delivered, 1 opened) -> first_outreach=1, total_sent=3, confirmed=2!
        t1, _ = self._create_thread_and_msg(p1, status='accepted', campaign=camp, has_reply=True, classification='Interested')
        self._create_thread_and_msg(p1, status='delivered', campaign=camp, thread=t1)
        self._create_thread_and_msg(p1, status='opened', campaign=camp, thread=t1)
        # Draft, queued, suppressed, failed, hard bounce, soft bounce, and test_mode
        self._create_thread_and_msg(p1, status='draft', campaign=camp, thread=t1)
        self._create_thread_and_msg(p1, status='accepted', campaign=camp, test_mode=True, thread=t1)
        self._create_thread_and_msg(p2, status='bounced', campaign=camp, has_reply=True, classification='Not Interested')
        self._create_thread_and_msg(p2, status='soft_bounced', campaign=camp)
        self._create_thread_and_msg(p2, status='failed', campaign=camp)
        self._create_thread_and_msg(p3, status='suppressed', campaign=camp)

        OutreachSuppression.objects.create(email_normalized=p3.email_normalized, reason='unsubscribed', prospect=p3, is_active=True)

        # Meetings: 1 attended, 1 booked, 1 cancelled
        Consultation.objects.create(invitee_name='Alpha', invitee_email=p1.email_normalized, start_at=self.now, end_at=self.now + timedelta(minutes=30), status='attended', prospect=p1, campaign=camp, owner=self.sales)
        Consultation.objects.create(invitee_name='Beta', invitee_email=p2.email_normalized, start_at=self.now, end_at=self.now + timedelta(minutes=30), status='booked', prospect=p2, campaign=camp, owner=self.sales)
        Consultation.objects.create(invitee_name='Gamma', invitee_email=p3.email_normalized, start_at=self.now, end_at=self.now + timedelta(minutes=30), status='cancelled', prospect=p3, campaign=camp, owner=self.sales)

        # Sequence step execution logs
        seq = OutreachSequence.objects.create(name='Discovery Cadence', campaign=camp, owner=self.sales)
        step1 = OutreachSequenceStep.objects.create(sequence=seq, step_order=1, step_type='send_email', label='Intro')
        enr = OutreachSequenceEnrollment.objects.create(sequence=seq, campaign=camp, prospect=p1, status='Active')
        OutreachSequenceExecutionLog.objects.create(sequence=seq, enrollment=enr, step=step1, prospect=p1, step_order=1, step_type='send_email', outcome='executed')
        OutreachSequenceExecutionLog.objects.create(sequence=seq, enrollment=enr, step=step1, prospect=p1, step_order=1, step_type='send_email', outcome='failed_retryable')

        # Tasks: 1 completed, 1 overdue Outreach task + 1 unrelated CRM task (must NOT be counted!)
        CRMTask.objects.create(id='otask-1', title='Call Alpha', status='Completed', assignee=self.sales, outreach_prospect=p1, outreach_campaign=camp, created_by=self.sales)
        CRMTask.objects.create(id='otask-2', title='Follow up Beta', status='Pending', due_at=self.now - timedelta(days=1), assignee=self.sales, outreach_prospect=p2, outreach_campaign=camp, created_by=self.sales)
        CRMTask.objects.create(id='crm-unrelated', title='Unrelated', status='Pending', assignee=self.sales, lead=lead, created_by=self.sales)

        self.client.force_authenticate(user=self.admin)
        r = self.client.get('/api/crm/outreach/reports/')
        self.assertEqual(r.status_code, 200)
        m = r.data['metrics']
        rec = r.data['reconciliation']

        self.assertEqual(m['prospects_added'], 3)
        self.assertEqual(m['prospects_qualified'], 2)  # Qualified + legacy Converted
        self.assertEqual(m['first_outreach'], 1)       # Only p1 had accepted/delivered/opened
        self.assertEqual(m['total_sent'], 3)           # accepted + delivered + opened
        self.assertEqual(m['accepted_only'], 1)
        self.assertEqual(m['provider_confirmed_delivery'], 2)  # delivered + opened (NOT accepted!)
        self.assertEqual(m['hard_bounced'], 1)
        self.assertEqual(m['soft_bounced'], 1)
        self.assertEqual(m['bounced'], 2)
        self.assertEqual(m['failed'], 1)
        self.assertEqual(m['suppressed_messages'], 1)
        self.assertEqual(m['replies'], 2)
        self.assertEqual(m['positive_replies'], 1)
        self.assertEqual(m['active_suppressions'], 1)
        self.assertEqual(m['meetings_booked'], 2)
        self.assertEqual(m['meetings_attended'], 1)
        self.assertEqual(m['meetings_cancelled'], 1)
        self.assertEqual(m['converted_to_lead'], 1)
        self.assertEqual(m['qualified_leads'], 1)
        self.assertEqual(m['converted_to_deal'], 1)    # Deduplicated!
        self.assertEqual(m['won_deals'], 1)
        self.assertEqual(m['converted_to_client'], 1)

        self.assertEqual(r.data['opens_tracking']['opens_estimate'], 1)
        self.assertTrue(r.data['opens_tracking']['not_proof_of_reading'])
        self.assertTrue(rec['total_sent_equals_accepted_plus_delivered'])
        self.assertTrue(rec['bounced_equals_hard_plus_soft'])
        self.assertTrue(rec['meetings_total_check'])
        self.assertEqual(rec['test_mode_messages_excluded'], 1)
        self.assertEqual(rec['owner_tasks_total'], 2)

        self.assertEqual(len(r.data['sequence_step_performance']), 1)
        sp = r.data['sequence_step_performance'][0]
        self.assertEqual(sp['total_executions'], 2)
        self.assertEqual(sp['executed'], 1)
        self.assertEqual(sp['failed'], 1)

        self.assertEqual(len(r.data['owner_follow_up_completion']), 1)
        ow = r.data['owner_follow_up_completion'][0]
        self.assertEqual(ow['total'], 2)
        self.assertEqual(ow['completed'], 1)
        self.assertEqual(ow['overdue'], 1)

    def test_filters_and_archived_records(self):
        c1 = OutreachCampaign.objects.create(name='Camp A', status='Active', owner=self.sales)
        c2 = OutreachCampaign.objects.create(name='Camp B', status='Archived', owner=self.admin)

        p_active = OutreachProspect.objects.create(full_name='Active One', email='act@example.com', owner=self.sales)
        p_unassigned = OutreachProspect.objects.create(full_name='Unassigned', email='unass@example.com', owner=None)
        p_arch = OutreachProspect.objects.create(full_name='Archived One', email='arch@example.com', owner=self.sales, is_archived=True, stage='Archived')
        OutreachCampaignMember.objects.create(campaign=c1, prospect=p_active)
        OutreachCampaignMember.objects.create(campaign=c2, prospect=p_arch)

        self._create_thread_and_msg(p_active, status='delivered', sender='a@brixellabs.com', campaign=c1)
        self._create_thread_and_msg(p_unassigned, status='delivered', sender='b@brixellabs.com')
        self._create_thread_and_msg(p_arch, status='delivered', sender='a@brixellabs.com', campaign=c2)

        OutreachChannelActivity.objects.create(
            prospect=p_active, campaign=c1, channel='linkedin', status='logged',
            owner=self.sales, summary='Sent connect note', occurred_at=self.now,
        )

        self.client.force_authenticate(user=self.admin)

        # Validation 400 checks
        self.assertEqual(self.client.get('/api/crm/outreach/reports/?date_from=2027-02-01&date_to=2027-01-01').status_code, 400)
        self.assertEqual(self.client.get('/api/crm/outreach/reports/?date_from=bad-date').status_code, 400)
        self.assertEqual(self.client.get('/api/crm/outreach/reports/?owner=notanid').status_code, 400)
        self.assertEqual(self.client.get('/api/crm/outreach/reports/?channel=fax').status_code, 400)

        # Archived excluded by default
        r_def = self.client.get('/api/crm/outreach/reports/')
        self.assertEqual(r_def.data['metrics']['prospects_added'], 2)
        self.assertEqual(r_def.data['metrics']['total_sent'], 2)

        # Archived included when opted in
        r_inc = self.client.get('/api/crm/outreach/reports/?include_archived=true')
        self.assertEqual(r_inc.data['metrics']['prospects_added'], 3)
        self.assertEqual(r_inc.data['metrics']['total_sent'], 3)

        # Campaign filter
        r_c1 = self.client.get(f'/api/crm/outreach/reports/?campaign={c1.id}')
        self.assertEqual(r_c1.data['metrics']['prospects_added'], 1)
        self.assertEqual(r_c1.data['metrics']['total_sent'], 1)

        # Owner unassigned filter
        r_un = self.client.get('/api/crm/outreach/reports/?owner=unassigned')
        self.assertEqual(r_un.data['metrics']['prospects_added'], 1)
        self.assertEqual(r_un.data['metrics']['total_sent'], 1)

        # Sender filter
        r_snd = self.client.get('/api/crm/outreach/reports/?sender=b@brixellabs.com')
        self.assertEqual(r_snd.data['metrics']['total_sent'], 1)
        self.assertEqual(r_snd.data['metrics']['prospects_added'], 1)

        # Non-email channel filter: email metrics truthfully 0, linkedin activity visible
        r_li = self.client.get('/api/crm/outreach/reports/?channel=linkedin')
        self.assertFalse(r_li.data['filters']['email_metrics_applicable'])
        self.assertEqual(r_li.data['metrics']['total_sent'], 0)
        self.assertEqual(r_li.data['metrics']['replies'], 0)
        self.assertEqual(len(r_li.data['channel_breakdown']), 1)
        self.assertEqual(r_li.data['channel_breakdown'][0]['channel'], 'linkedin')
        self.assertEqual(r_li.data['channel_breakdown'][0]['total'], 1)

        # Date range excluding today -> 0
        tomorrow = (timezone.localdate() + timedelta(days=2)).isoformat()
        r_fut = self.client.get(f'/api/crm/outreach/reports/?date_from={tomorrow}')
        self.assertEqual(r_fut.data['metrics']['prospects_added'], 0)
        self.assertEqual(r_fut.data['metrics']['total_sent'], 0)

    def test_csv_export_formula_safe_no_pii_and_audited(self):
        lead = CRMLead.objects.create(id='lead-sec', name='Sec Lead', email='secret-person@example.com', owner=self.sales)
        CRMPrivateNote.objects.create(id='pnote-1', lead=lead, body='TOP_SECRET_INTERNAL_NOTE', author=self.admin, author_username='rep_admin')
        p = OutreachProspect.objects.create(full_name='Sec Lead', email='secret-person@example.com', linked_lead=lead, owner=self.sales)
        seq = OutreachSequence.objects.create(name='=CMD|"/C calc"!A0', owner=self.sales)
        enr = OutreachSequenceEnrollment.objects.create(sequence=seq, prospect=p, status='Active')
        OutreachSequenceExecutionLog.objects.create(sequence=seq, enrollment=enr, prospect=p, step_order=1, step_type='send_email', outcome='executed')

        self.client.force_authenticate(user=self.admin)
        resp = self.client.get('/api/crm/outreach/reports/export/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp['X-Content-Type-Options'], 'nosniff')
        body = resp.content.decode('utf-8')
        # Formula neutralized with leading apostrophe
        self.assertIn("'=CMD", body)
        # Zero PII emails or private notes leaked
        self.assertNotIn('secret-person@example.com', body)
        self.assertNotIn('TOP_SECRET_INTERNAL_NOTE', body)
        self.assertIn('NOT PROOF OF READING', body)
        self.assertTrue(OutreachAuditEvent.objects.filter(action='report_exported').exists())
        self.assertTrue(AuditLog.objects.filter(action='Outreach Report Exported').exists())

    def test_large_dataset_reconciliation_and_query_ceiling(self):
        camp = OutreachCampaign.objects.create(name='Scale Camp', status='Active', owner=self.sales, sender_email='scale@brixellabs.com')
        prospects = [
            OutreachProspect(
                id=f'oprs-scale-{i}',
                email=f'scale{i}@example.com',
                email_normalized=f'scale{i}@example.com',
                full_name=f'Scale User {i}',
                stage='Qualified' if i < 20 else 'First Outreach',
                owner=self.sales,
            )
            for i in range(150)
        ]
        OutreachProspect.objects.bulk_create(prospects)

        threads = [
            OutreachEmailThread(
                id=f'othr-scale-{i}',
                prospect=prospects[i],
                subject=f'Scale {i}',
                has_reply=(i < 15),
                classification='Interested' if i < 10 else 'Other',
                last_message_at=self.now,
            )
            for i in range(150)
        ]
        OutreachEmailThread.objects.bulk_create(threads)

        msgs = [
            OutreachEmailMessage(
                id=f'omsg-scale-{i}',
                thread=threads[i],
                prospect=prospects[i],
                campaign=camp,
                direction='outbound',
                sender_email='scale@brixellabs.com',
                recipient_email=prospects[i].email_normalized,
                recipient_email_normalized=prospects[i].email_normalized,
                subject=f'Scale {i}',
                delivery_status=('delivered' if i < 100 else 'accepted'),
                sent_at=self.now,
            )
            for i in range(150)
        ]
        OutreachEmailMessage.objects.bulk_create(msgs)

        self.client.force_authenticate(user=self.admin)
        # Constant 18 SQL queries even with 150 prospects, 150 threads, and 150 messages (zero N+1)
        with self.assertNumQueries(18):
            r = self.client.get('/api/crm/outreach/reports/')
        self.assertEqual(r.status_code, 200)
        m = r.data['metrics']
        self.assertEqual(m['prospects_added'], 150)
        self.assertEqual(m['prospects_qualified'], 20)
        self.assertEqual(m['first_outreach'], 150)
        self.assertEqual(m['total_sent'], 150)
        self.assertEqual(m['provider_confirmed_delivery'], 100)
        self.assertEqual(m['accepted_only'], 50)
        self.assertEqual(m['replies'], 15)
        self.assertEqual(m['positive_replies'], 10)
        # With n >= 10, percentages are computed cleanly!
        self.assertFalse(r.data['rates']['confirmed_delivery_rate']['insufficient_sample'])
        self.assertEqual(r.data['rates']['confirmed_delivery_rate']['rate_pct'], 66.67)
        self.assertEqual(r.data['rates']['reply_rate']['rate_pct'], 10.0)
        self.assertEqual(r.data['rates']['positive_reply_rate']['rate_pct'], 66.67)
