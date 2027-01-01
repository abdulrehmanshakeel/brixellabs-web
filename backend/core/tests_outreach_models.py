"""
Tests for the additive Outreach data foundation:
- CRUD, normalization, and validation across all Outreach models
- Relationships & linking to existing Inquiry, CRMLead, CRMClient, CRMTask,
  CRMEmailTemplate, and CRMEmailLog without parallel copies
- Duplicate detection & global suppression checks
- Unique constraints, partial unique constraints, CheckConstraints, and append-only audit guard
- Existing-model backward compatibility
"""

from datetime import timedelta
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from core.models import (
    CRMClient,
    CRMEmailLog,
    CRMEmailTemplate,
    CRMLead,
    CRMTask,
    Inquiry,
    OutreachAuditEvent,
    OutreachCampaign,
    OutreachCampaignMember,
    OutreachCompany,
    OutreachConsentRecord,
    OutreachEmailMessage,
    OutreachEmailThread,
    OutreachProspect,
    OutreachSequence,
    OutreachSequenceEnrollment,
    OutreachSequenceStep,
    OutreachSuppression,
    OutreachWebhookEvent,
)
from core.outreach_utils import (
    find_duplicate_prospects,
    is_email_suppressed,
    normalize_company_name,
    normalize_domain,
    normalize_email,
    normalize_tags,
    record_outreach_audit,
)

User = get_user_model()


class OutreachNormalizationAndDuplicateTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='outreach_owner',
            email='owner@brixellabs.test',
            password='TestOnly-Pass-2026!',
            is_staff=True,
        )
        self.inquiry = Inquiry.objects.create(
            id='inq-out-1',
            name='Nadia Tariq',
            email='nadia@acme.io',
            company='Acme Labs',
            service='AI Agents',
            project_brief='Testing cross-model duplicate check',
        )
        self.lead = CRMLead.objects.create(
            id='lead-out-1',
            source_inquiry=self.inquiry,
            name='Nadia Tariq',
            email='nadia@acme.io',
            company='Acme Labs',
            stage='Qualified',
            owner=self.user,
        )
        self.client_obj = CRMClient.objects.create(
            id='cli-out-1',
            source_lead=self.lead,
            company_name='Acme Labs',
            contact_name='Nadia Tariq',
            email='nadia@acme.io',
            owner=self.user,
        )

    def test_normalization_helpers(self):
        self.assertEqual(normalize_email('  ALICE@Example.COM '), 'alice@example.com')
        with self.assertRaises(ValidationError):
            normalize_email('not-an-email')
        with self.assertRaises(ValidationError):
            normalize_email('alice@localhost')

        self.assertEqual(normalize_domain('https://WWW.Acme.IO/about?ref=1'), 'acme.io')
        self.assertEqual(normalize_domain('acme.io.'), 'acme.io')
        self.assertEqual(normalize_domain(''), '')

        self.assertEqual(normalize_company_name('  Acme   Labs  '), 'acme labs')
        self.assertEqual(normalize_tags([' AI ', 'saas', 'ai', '', '  B2B  ']), ['ai', 'saas', 'b2b'])

    def test_duplicate_detection_cross_checks_crm_and_suppression(self):
        company = OutreachCompany.objects.create(
            name='Acme Labs',
            website='https://www.acme.io/home',
            country='Pakistan',
            owner=self.user,
            linked_client=self.client_obj,
        )
        self.assertEqual(company.domain_normalized, 'acme.io')

        # Existing Inquiry/Lead/Client overlap detected before creating prospect
        pre = find_duplicate_prospects(email='NADIA@ACME.IO', domain='acme.io', company_name='Acme Labs')
        self.assertEqual(pre['match_type'], 'potential')
        self.assertEqual(len(pre['existing_inquiries']), 1)
        self.assertEqual(len(pre['existing_leads']), 1)
        self.assertEqual(len(pre['existing_clients']), 1)
        self.assertFalse(pre['suppressed'])

        prospect = OutreachProspect.objects.create(
            email='Nadia@Acme.IO',
            first_name='Nadia',
            last_name='Tariq',
            company=company,
            source='CSV Import',
            stage='Qualified',
            priority='High',
            tags=['AI', 'Enterprise', 'ai'],
            next_action='Send intro email',
            next_action_at=timezone.now() + timedelta(days=1),
            owner=self.user,
            linked_lead=self.lead,
            linked_client=self.client_obj,
            matched_inquiry=self.inquiry,
        )
        self.assertEqual(prospect.email_normalized, 'nadia@acme.io')
        self.assertEqual(prospect.full_name, 'Nadia Tariq')
        self.assertEqual(prospect.company_name, 'Acme Labs')
        self.assertEqual(prospect.tags, ['ai', 'enterprise'])

        # Exact duplicate by email
        dup = find_duplicate_prospects(email='nadia@acme.io')
        self.assertEqual(dup['match_type'], 'exact')
        self.assertEqual(dup['exact_prospect'].id, prospect.id)

        # Potential duplicate by same domain/company for a different colleague
        colleague_check = find_duplicate_prospects(email='omar@acme.io', domain='https://acme.io')
        self.assertEqual(colleague_check['match_type'], 'potential')
        self.assertIsNone(colleague_check['exact_prospect'])
        self.assertEqual(len(colleague_check['potential_prospects']), 1)

        # Suppression check honors active entries only
        sup = OutreachSuppression.objects.create(
            email_normalized='  NADIA@ACME.IO ',
            reason='unsubscribed',
            source='One-click unsubscribe',
            prospect=prospect,
        )
        self.assertTrue(is_email_suppressed('nadia@acme.io'))
        self.assertTrue(find_duplicate_prospects(email='nadia@acme.io')['suppressed'])
        sup.is_active = False
        sup.save()
        self.assertFalse(is_email_suppressed('nadia@acme.io'))


class OutreachSchemaConstraintsAndRelationshipsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='outreach_mgr',
            email='mgr@brixellabs.test',
            password='TestOnly-Pass-2026!',
            is_staff=True,
        )
        self.company = OutreachCompany.objects.create(name='Beta Corp', website='https://beta.dev', owner=self.user)
        self.prospect = OutreachProspect.objects.create(
            email='founder@beta.dev',
            first_name='Zain',
            last_name='Ali',
            company=self.company,
            owner=self.user,
            source='Manual Entry',
        )
        self.campaign = OutreachCampaign.objects.create(
            name='Q1 AI Automation Outreach',
            status='Draft',
            daily_send_cap=25,
            send_window_start=9,
            send_window_end=18,
            owner=self.user,
        )
        self.sequence = OutreachSequence.objects.create(
            campaign=self.campaign,
            name='3-Step Intro Cadence',
            owner=self.user,
        )
        self.template = CRMEmailTemplate.objects.create(
            id='tpl-out-1',
            name='Outreach Intro',
            slug='outreach-intro',
            category='Lead',
            subject_template='Hello {{ recipient_name }}',
            body_template='Hi {{ recipient_name }}, quick note about {{ company_name }}.',
        )

    def test_unique_constraints_and_partial_domain_uniqueness(self):
        # Empty domain allowed multiple times (partial unique constraint)
        OutreachCompany.objects.create(name='No Domain A', website='')
        OutreachCompany.objects.create(name='No Domain B', website='')

        # Duplicate non-empty normalized domain rejected at DB level
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                OutreachCompany.objects.bulk_create([
                    OutreachCompany(
                        id='ocom-dup-test',
                        name='Beta Duplicate',
                        name_normalized='beta duplicate',
                        domain_normalized='beta.dev',
                    )
                ])

        # Duplicate prospect normalized email rejected
        with self.assertRaises(ValidationError):
            OutreachProspect.objects.create(email='FOUNDER@BETA.DEV', full_name='Dup')

        # Duplicate campaign membership rejected
        OutreachCampaignMember.objects.create(campaign=self.campaign, prospect=self.prospect)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                OutreachCampaignMember.objects.create(campaign=self.campaign, prospect=self.prospect)

        # Duplicate sequence enrollment rejected
        OutreachSequenceEnrollment.objects.create(
            sequence=self.sequence,
            campaign=self.campaign,
            prospect=self.prospect,
            status='Pending',
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                OutreachSequenceEnrollment.objects.create(sequence=self.sequence, prospect=self.prospect)

        # Duplicate sequence step order rejected
        OutreachSequenceStep.objects.create(
            sequence=self.sequence,
            step_order=1,
            channel='email',
            delay_days=0,
            subject_template='Hi {{ recipient_name }}',
            body_template='Hello from BrixelLabs.',
            email_template=self.template,
        )
        with self.assertRaises((ValidationError, IntegrityError)):
            with transaction.atomic():
                OutreachSequenceStep.objects.create(sequence=self.sequence, step_order=1, channel='manual_call')

    def test_campaign_and_template_validation(self):
        bad_camp = OutreachCampaign(name='Bad Window', send_window_start=18, send_window_end=9)
        with self.assertRaises(ValidationError):
            bad_camp.full_clean()

        bad_cap = OutreachCampaign(name='Bad Cap', daily_send_cap=999)
        with self.assertRaises(ValidationError):
            bad_cap.full_clean()

        bad_step = OutreachSequenceStep(
            sequence=self.sequence,
            step_order=2,
            channel='email',
            subject_template='{% load evil %}',
            body_template='Hi {{ unknown_var }}',
        )
        with self.assertRaises(ValidationError):
            bad_step.full_clean()

    def test_threads_messages_webhooks_consent_tasks_and_audit(self):
        # Unmatched inbound threads are allowed safely so ambiguous/unlinked replies
        # can wait in Inbox for human resolution (0016_outreach_inbox).
        orphan = OutreachEmailThread.objects.create(
            provider='resend',
            subject='Unmatched inbound thread',
            resolution_status='unmatched',
        )
        self.assertIsNone(orphan.prospect)
        self.assertEqual(orphan.resolution_status, 'unmatched')
        orphan.delete()

        thread = OutreachEmailThread.objects.create(
            provider='resend',
            provider_thread_id='thr_001',
            subject='Intro for Beta Corp',
            prospect=self.prospect,
            message_count=1,
        )
        # Duplicate provider thread ID rejected
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                OutreachEmailThread.objects.create(
                    provider='resend',
                    provider_thread_id='thr_001',
                    prospect=self.prospect,
                )

        # Link message to existing CRMEmailLog without duplicating CRM logic
        lead = CRMLead.objects.create(id='lead-out-2', name='Zain Ali', email='founder@beta.dev', owner=self.user)
        crm_log = CRMEmailLog.objects.create(
            id='emlog-out-1',
            lead=lead,
            recipient_email='founder@beta.dev',
            subject='Intro',
            body_text='Body',
            provider='resend',
            delivery_status='queued',
        )
        msg = OutreachEmailMessage.objects.create(
            thread=thread,
            prospect=self.prospect,
            campaign=self.campaign,
            crm_email_log=crm_log,
            direction='outbound',
            recipient_email='FOUNDER@BETA.DEV',
            subject='Intro for Beta Corp',
            body_text='Hi Zain',
            provider='resend',
            provider_message_id='msg_001',
            delivery_status='queued',
            idempotency_key='ocmp:1:step:1:founder',
        )
        self.assertEqual(msg.recipient_email_normalized, 'founder@beta.dev')

        # Duplicate provider message ID rejected
        with self.assertRaises((ValidationError, IntegrityError)):
            with transaction.atomic():
                OutreachEmailMessage.objects.create(
                    thread=thread,
                    prospect=self.prospect,
                    direction='outbound',
                    recipient_email='founder@beta.dev',
                    subject='Dup',
                    provider='resend',
                    provider_message_id='msg_001',
                )

        # Idempotent webhook ledger
        wh = OutreachWebhookEvent.objects.create(
            provider='resend',
            event_id='evt_123',
            event_type='email.delivered',
            signature_verified=True,
            processing_status='processed',
            related_message=msg,
            payload_summary={'message_id': 'msg_001'},
        )
        self.assertEqual(wh.processing_status, 'processed')
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                OutreachWebhookEvent.objects.create(
                    provider='resend',
                    event_id='evt_123',
                    event_type='email.delivered',
                )

        # Consent record
        consent = OutreachConsentRecord.objects.create(
            prospect=self.prospect,
            email_normalized='FOUNDER@BETA.DEV',
            lawful_basis='legitimate_interest',
            consent_status='implied',
            source='Public B2B website',
            captured_at=timezone.now(),
        )
        self.assertEqual(consent.email_normalized, 'founder@beta.dev')

        # Reuse existing CRMTask (zero parallel task table)
        task = CRMTask.objects.create(
            id='tsk-out-1',
            title='Follow up Zain on LinkedIn',
            assignee=self.user,
            created_by=self.user,
            lead=lead,
            outreach_prospect=self.prospect,
            outreach_campaign=self.campaign,
        )
        self.assertEqual(task.outreach_prospect_id, self.prospect.id)
        self.assertEqual(self.prospect.tasks.count(), 1)

        # Existing CRMTask without outreach links stays 100% compatible
        legacy_task = CRMTask.objects.create(id='tsk-legacy-1', title='Legacy task', lead=lead)
        self.assertIsNone(legacy_task.outreach_prospect_id)

        # Append-only OutreachAuditEvent cannot be deleted
        aud = record_outreach_audit(
            action='prospect_created',
            summary='Created prospect Zain Ali',
            actor=self.user.username,
            prospect=self.prospect,
            campaign=self.campaign,
            lead=lead,
        )
        with self.assertRaises(PermissionError):
            aud.delete()
