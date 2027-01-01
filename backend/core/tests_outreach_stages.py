"""
Automated tests for Outreach Prospect stages, exception states, non-linear transitions,
compliance/delivery-block guards, sequence pause on reply, Qualified -> CRM Lead linking
without duplication, append-only stage history, race conditions, and RBAC permissions.
"""

from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APITestCase

from .crm_permissions import (
    CRM_GROUP_ADMIN,
    CRM_GROUP_DELIVERY,
    CRM_GROUP_SALES,
    CRM_GROUP_VIEWER,
)
from .models import (
    CRMLead,
    OutreachAuditEvent,
    OutreachProspect,
    OutreachSequence,
    OutreachSequenceEnrollment,
    OutreachStageHistory,
    OutreachSuppression,
)
from .outreach_inbox_utils import ingest_inbound_message


def _make_user(username, group_name):
    user = User.objects.create_user(
        username=username, email=f"{username}@brixellabs.test", password='pw-test-123', is_staff=True
    )
    grp, _ = Group.objects.get_or_create(name=group_name)
    user.groups.add(grp)
    return user


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class OutreachStagesTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.admin = _make_user('stg_admin', CRM_GROUP_ADMIN)
        self.sales = _make_user('stg_sales', CRM_GROUP_SALES)
        self.delivery = _make_user('stg_delivery', CRM_GROUP_DELIVERY)
        self.viewer = _make_user('stg_viewer', CRM_GROUP_VIEWER)

        self.prospect = OutreachProspect.objects.create(
            full_name='Tariq Mehmood',
            email='tariq@nova.example',
            company_name='Nova AI',
            stage='New Prospect',
        )
        self.seq = OutreachSequence.objects.create(name='Founders Q1', is_active=True)
        self.enrollment = OutreachSequenceEnrollment.objects.create(
            sequence=self.seq,
            prospect=self.prospect,
            status='Active',
        )

    def test_stages_meta_and_rbac_permissions(self):
        self.assertEqual(self.client.get('/api/crm/outreach/stages/').status_code, 401)

        self.client.force_authenticate(user=self.delivery)
        self.assertEqual(self.client.get('/api/crm/outreach/stages/').status_code, 403)

        self.client.force_authenticate(user=self.viewer)
        # Viewer cannot mutate stage
        self.assertEqual(
            self.client.post(f'/api/crm/outreach/prospects/{self.prospect.id}/stage/', {'stage': 'Qualified'}, format='json').status_code,
            403,
        )

        self.client.force_authenticate(user=self.sales)
        meta = self.client.get('/api/crm/outreach/stages/')
        self.assertEqual(meta.status_code, 200)
        prim = [s['value'] for s in meta.data['primary_stages']]
        exc = [s['value'] for s in meta.data['exception_states']]
        self.assertEqual(prim, ['New Prospect', 'First Outreach', 'Waiting', 'Reply Received', 'Needs Attention', 'Qualified'])
        self.assertEqual(exc, ['Not Interested', 'Unsubscribed', 'Bounced', 'Invalid Address', 'Archived'])

    def test_non_linear_transitions_and_history_logging(self):
        self.client.force_authenticate(user=self.sales)
        # Jump directly New Prospect -> Qualified (does not force intermediate stages)
        r = self.client.post(
            f'/api/crm/outreach/prospects/{self.prospect.id}/stage/',
            {'stage': 'Qualified', 'reason': 'Warm referral confirmed budget.'},
            format='json',
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['prospect']['stage'], 'Qualified')

        # Qualified cannot silently revert to New Prospect
        bad_revert = self.client.post(
            f'/api/crm/outreach/prospects/{self.prospect.id}/stage/',
            {'stage': 'New Prospect', 'reason': 'Oops'},
            format='json',
        )
        self.assertEqual(bad_revert.status_code, 400)

        # Invalid stage name rejected
        bad_name = self.client.post(
            f'/api/crm/outreach/prospects/{self.prospect.id}/stage/',
            {'stage': 'MagicStage'},
            format='json',
        )
        self.assertEqual(bad_name.status_code, 400)

        # Append-only history records actor, timestamp, from/to, reason
        hist_res = self.client.get(f'/api/crm/outreach/prospects/{self.prospect.id}/stage-history/')
        self.assertEqual(hist_res.status_code, 200)
        self.assertEqual(len(hist_res.data['results']), 1)
        entry = hist_res.data['results'][0]
        self.assertEqual(entry['from_stage'], 'New Prospect')
        self.assertEqual(entry['to_stage'], 'Qualified')
        self.assertEqual(entry['actor'], 'stg_sales')
        self.assertEqual(entry['reason'], 'Warm referral confirmed budget.')
        self.assertTrue(entry['created_at'])
        with self.assertRaises(PermissionError):
            OutreachStageHistory.objects.first().delete()
        self.assertTrue(OutreachAuditEvent.objects.filter(action='prospect_stage_changed', prospect=self.prospect).exists())

    def test_first_approved_outreach_and_race_condition_guard(self):
        self.client.force_authenticate(user=self.sales)
        # First outreach advances New Prospect -> First Outreach
        r1 = self.client.post(
            f'/api/crm/outreach/prospects/{self.prospect.id}/first-outreach/',
            {'reason': 'Approved intro sent via sandbox.'},
            format='json',
        )
        self.assertEqual(r1.status_code, 200)
        self.assertTrue(r1.data['changed'])
        self.assertEqual(r1.data['stage'], 'First Outreach')

        # Repeating first outreach does not overwrite stage
        r2 = self.client.post(
            f'/api/crm/outreach/prospects/{self.prospect.id}/first-outreach/',
            {'reason': 'Follow-up'},
            format='json',
        )
        self.assertEqual(r2.status_code, 200)
        self.assertFalse(r2.data['changed'])

        # Optimistic concurrency race check (stale expected_stage -> 409 Conflict)
        stale = self.client.post(
            f'/api/crm/outreach/prospects/{self.prospect.id}/stage/',
            {'stage': 'Waiting', 'expected_stage': 'New Prospect', 'reason': 'Stale tab'},
            format='json',
        )
        self.assertEqual(stale.status_code, 409)

    def test_needs_attention_requires_reason_and_next_action(self):
        self.client.force_authenticate(user=self.sales)
        # Missing reason & next_action -> 400
        self.assertEqual(
            self.client.post(
                f'/api/crm/outreach/prospects/{self.prospect.id}/stage/',
                {'stage': 'Needs Attention'},
                format='json',
            ).status_code,
            400,
        )
        # Missing next_action -> 400
        self.assertEqual(
            self.client.post(
                f'/api/crm/outreach/prospects/{self.prospect.id}/stage/',
                {'stage': 'Needs Attention', 'reason': 'Unclear role'},
                format='json',
            ).status_code,
            400,
        )
        # Valid with both -> 200
        ok = self.client.post(
            f'/api/crm/outreach/prospects/{self.prospect.id}/stage/',
            {'stage': 'Needs Attention', 'reason': 'Unclear role', 'next_action': 'Verify CTO on LinkedIn'},
            format='json',
        )
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.data['prospect']['attention_reason'], 'Unclear role')
        self.assertEqual(ok.data['prospect']['next_action'], 'Verify CTO on LinkedIn')

    def test_verified_inbound_reply_pauses_sequences_and_marks_reply_received(self):
        ingest_inbound_message({
            'provider_message_id': 'msg-rep-stg-1',
            'sender_email': 'tariq@nova.example',
            'subject': 'Re: AI Partnership',
            'body_text': 'Interested! Can we chat Thursday?',
        }, provider='sandbox_test', actor='sync_bot')
        self.prospect.refresh_from_db()
        self.enrollment.refresh_from_db()
        self.assertEqual(self.prospect.stage, 'Reply Received')
        self.assertEqual(self.enrollment.status, 'Paused')
        self.assertTrue(OutreachStageHistory.objects.filter(prospect=self.prospect, to_stage='Reply Received').exists())

    def test_bounce_unsubscribe_invalid_and_admin_override(self):
        self.client.force_authenticate(user=self.sales)
        # Bounce blocks unsafe retries
        b_res = self.client.post(
            f'/api/crm/outreach/prospects/{self.prospect.id}/stage/',
            {'stage': 'Bounced', 'reason': '550 5.1.1 user unknown'},
            format='json',
        )
        self.assertEqual(b_res.status_code, 200)
        self.assertTrue(b_res.data['prospect']['delivery_blocked'])
        self.enrollment.refresh_from_db()
        self.assertEqual(self.enrollment.status, 'Bounced')

        # Retry first outreach blocked -> 409
        self.assertEqual(
            self.client.post(f'/api/crm/outreach/prospects/{self.prospect.id}/first-outreach/', format='json').status_code,
            409,
        )
        # Sales cannot override delivery block -> 403
        self.assertEqual(
            self.client.post(
                f'/api/crm/outreach/prospects/{self.prospect.id}/stage/',
                {'stage': 'First Outreach', 'reason': 'Force retry', 'override_compliance': True},
                format='json',
            ).status_code,
            403,
        )

        # Unsubscribe immediately suppresses future outreach
        p2 = OutreachProspect.objects.create(full_name='Opt Out', email='optout@nova.example', stage='Waiting')
        self.client.post(
            f'/api/crm/outreach/prospects/{p2.id}/stage/',
            {'stage': 'Unsubscribed', 'reason': 'Replied opt out'},
            format='json',
        )
        self.assertTrue(OutreachSuppression.objects.filter(email_normalized='optout@nova.example', is_active=True).exists())
        self.assertEqual(
            self.client.post(
                f'/api/crm/outreach/prospects/{p2.id}/stage/',
                {'stage': 'Waiting', 'reason': 'Accidental retry'},
                format='json',
            ).status_code,
            409,
        )

        # Admin MAY explicitly override with documented compliance reason
        self.client.force_authenticate(user=self.admin)
        ov = self.client.post(
            f'/api/crm/outreach/prospects/{p2.id}/stage/',
            {'stage': 'New Prospect', 'reason': 'User re-opted in via written email.', 'override_compliance': True},
            format='json',
        )
        self.assertEqual(ov.status_code, 200)
        self.assertFalse(ov.data['prospect']['delivery_blocked'])
        self.assertFalse(OutreachSuppression.objects.filter(email_normalized='optout@nova.example', is_active=True).exists())

    def test_qualified_links_or_converts_crm_lead_without_duplication(self):
        self.client.force_authenticate(user=self.sales)
        # Case 1: Fresh conversion creates exactly 1 CRMLead
        c1 = self.client.post(f'/api/crm/outreach/prospects/{self.prospect.id}/qualify-lead/', format='json')
        self.assertEqual(c1.status_code, 201)
        self.assertTrue(c1.data['created'])
        self.assertEqual(c1.data['stage'], 'Qualified')
        lead_id = c1.data['lead']['id']

        # Repeat click returns same lead — zero duplicates
        c2 = self.client.post(f'/api/crm/outreach/prospects/{self.prospect.id}/qualify-lead/', format='json')
        self.assertEqual(c2.status_code, 200)
        self.assertTrue(c2.data['already_linked'])
        self.assertEqual(c2.data['lead']['id'], lead_id)
        self.assertEqual(CRMLead.objects.filter(email__iexact='tariq@nova.example').count(), 1)

        # Case 2: Existing CRMLead matching email -> links WITHOUT creating duplicate
        existing = CRMLead.objects.create(
            id='lead-preexist-1', name='Pre Existing', email='existing@co.example', stage='Contacted'
        )
        p3 = OutreachProspect.objects.create(full_name='Pre Existing', email='existing@co.example', stage='Reply Received')
        c3 = self.client.post(f'/api/crm/outreach/prospects/{p3.id}/qualify-lead/', format='json')
        self.assertEqual(c3.status_code, 200)
        self.assertFalse(c3.data['created'])
        self.assertTrue(c3.data['matched_existing'])
        self.assertEqual(c3.data['lead']['id'], existing.id)
        self.assertEqual(CRMLead.objects.filter(email__iexact='existing@co.example').count(), 1)

    def test_archive_preserves_delivery_block_on_restore(self):
        self.client.force_authenticate(user=self.sales)
        self.client.post(
            f'/api/crm/outreach/prospects/{self.prospect.id}/stage/',
            {'stage': 'Invalid Address', 'reason': 'Hard syntax error'},
            format='json',
        )
        self.client.post(
            f'/api/crm/outreach/prospects/{self.prospect.id}/stage/',
            {'stage': 'Archived', 'reason': 'Cleanup'},
            format='json',
        )
        self.prospect.refresh_from_db()
        self.assertTrue(self.prospect.is_archived)
        self.assertTrue(self.prospect.delivery_blocked)

        # Restoring from Archived to Needs Attention keeps delivery_blocked=True
        res = self.client.post(
            f'/api/crm/outreach/prospects/{self.prospect.id}/stage/',
            {'stage': 'Needs Attention', 'reason': 'Find alternate email', 'next_action': 'Search LinkedIn'},
            format='json',
        )
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.data['prospect']['is_archived'])
        self.assertTrue(res.data['prospect']['delivery_blocked'])
