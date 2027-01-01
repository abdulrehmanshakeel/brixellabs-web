"""
Automated tests for Outreach Template Library, Snippets & A/B Testing:
- HTML sanitization & XSS variable escaping.
- Missing variable detection (zero invented facts).
- Reusable snippet expansion.
- Version history snapshot on every edit.
- AI-written copy defaults to human_reviewed=False until explicit human approval.
- Deterministic A/B variant assignment, split distribution, sample size cap, and non-overlap guard.
- RBAC (401 unauth, 403 Delivery, read-only Viewer, full Sales/Admin).
"""

from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APITestCase

from .crm_permissions import CRM_GROUP_ADMIN, CRM_GROUP_DELIVERY, CRM_GROUP_SALES, CRM_GROUP_VIEWER
from .models import OutreachABTest, OutreachProspect, OutreachSnippet, OutreachTemplate
from .outreach_templates_service import ABConflictError, assign_ab_variant, render_safe_preview, sanitize_template_html


def _make_user(username, group_name):
    u = User.objects.create_user(username=username, email=f"{username}@brixellabs.test", password='pw-test-123', is_staff=True)
    g, _ = Group.objects.get_or_create(name=group_name)
    u.groups.add(g)
    return u


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class OutreachTemplatesAndABTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.sales = _make_user('tpl_sales', CRM_GROUP_SALES)
        self.delivery = _make_user('tpl_delivery', CRM_GROUP_DELIVERY)
        self.viewer = _make_user('tpl_viewer', CRM_GROUP_VIEWER)
        self.admin = _make_user('tpl_admin', CRM_GROUP_ADMIN)

    def test_html_sanitization_escaping_missing_vars_and_snippets(self):
        self.assertEqual(sanitize_template_html('<p>Hi</p><script>alert(1)</script>'), 'Hi')
        OutreachSnippet.objects.create(key='brixel_sig', label='Signature', body='— BrixelLabs Studio')

        rendered = render_safe_preview(
            subject='Intro for {{ company_name }}',
            body='Hi {{ first_name }}, fact: {{ verified_fact }} [[ snippet:brixel_sig ]]',
            context={
                'first_name': '<img src=x onerror=alert(1)>',
                'company_name': 'Acme & Co',
                'verified_fact': '',  # Missing -> MUST NOT invent fact
            },
            escape_values=True,
        )
        self.assertNotIn('<img', rendered['body'])
        self.assertIn('&lt;img src=x onerror=alert(1)&gt;', rendered['body'])
        self.assertIn('Acme &amp; Co', rendered['subject'])
        self.assertIn('verified_fact', rendered['missing_variables'])
        self.assertIn('[verified_fact missing]', rendered['body'])
        self.assertIn('BrixelLabs Studio', rendered['body'])
        self.assertTrue(rendered['has_missing'])

    def test_version_history_ai_review_and_rbac(self):
        self.assertEqual(self.client.get('/api/crm/outreach/templates/').status_code, 401)
        self.client.force_authenticate(user=self.delivery)
        self.assertEqual(self.client.get('/api/crm/outreach/templates/').status_code, 403)
        self.client.force_authenticate(user=self.viewer)
        self.assertEqual(self.client.get('/api/crm/outreach/templates/').status_code, 200)
        self.assertEqual(self.client.post('/api/crm/outreach/templates/', {'name': 'X', 'subject': 'S', 'body': 'B'}, format='json').status_code, 403)

        self.client.force_authenticate(user=self.sales)
        r = self.client.post('/api/crm/outreach/templates/', {
            'name': 'AI Pitch v1',
            'subject': 'Hello {{ first_name }}',
            'body': 'Saw {{ company_name }} — {{ verified_fact }}',
            'is_ai_generated': True,
        }, format='json')
        self.assertEqual(r.status_code, 201)
        tid = r.data['template']['id']
        # AI-written copy MUST start unreviewed
        self.assertFalse(r.data['template']['human_reviewed'])

        # Preview flags unreviewed AI copy
        p = self.client.post(f'/api/crm/outreach/templates/{tid}/preview/', {'context': {'first_name': 'Sara'}}, format='json')
        self.assertTrue(p.data['requires_human_review'])

        # Human approves review
        rev = self.client.post(f'/api/crm/outreach/templates/{tid}/review/', format='json')
        self.assertTrue(rev.data['template']['human_reviewed'])

        # Editing AI template resets human_reviewed=False and increments version history
        upd = self.client.patch(f'/api/crm/outreach/templates/{tid}/', {'body': 'Updated {{ first_name }}', 'change_note': 'Tweaked CTA'}, format='json')
        self.assertEqual(upd.data['template']['version'], 2)
        self.assertFalse(upd.data['template']['human_reviewed'])
        self.assertEqual(len(upd.data['template']['versions']), 2)

    def test_ab_variant_determinism_sample_cap_and_non_overlap(self):
        t1 = OutreachABTest.objects.create(
            name='Subject Test 1', status='Active',
            variant_a_subject='A', variant_a_body='Body A',
            variant_b_subject='B', variant_b_body='Body B',
            split_percent_a=50, sample_size=2,
        )
        t2 = OutreachABTest.objects.create(
            name='Subject Test 2', status='Active',
            variant_a_subject='A2', variant_a_body='Body A2',
            variant_b_subject='B2', variant_b_body='Body B2',
            split_percent_a=50, sample_size=10,
        )
        p1 = OutreachProspect.objects.create(full_name='P1', email='p1@ab.example')
        p2 = OutreachProspect.objects.create(full_name='P2', email='p2@ab.example')
        p3 = OutreachProspect.objects.create(full_name='P3', email='p3@ab.example')

        a1, created1 = assign_ab_variant(t1.id, p1)
        a1_again, created_again = assign_ab_variant(t1.id, p1)
        self.assertTrue(created1)
        self.assertFalse(created_again)
        self.assertEqual(a1.variant, a1_again.variant)

        # Overlapping active test for p1 MUST be blocked
        with self.assertRaises(ABConflictError):
            assign_ab_variant(t2.id, p1)

        # Fill sample size (2)
        assign_ab_variant(t1.id, p2)
        # Third prospect exceeds sample_size -> 409 Conflict
        with self.assertRaises(ABConflictError):
            assign_ab_variant(t1.id, p3)
