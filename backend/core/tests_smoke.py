"""
Baseline smoke tests for existing critical BrixelLabs API routes and admin access.
MUST be run with --settings=brixellabs_backend.settings_test (isolated in-memory SQLite).
Does not touch production data or send outbound emails.
"""

from unittest.mock import patch
from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from core.models import AuditLog, Inquiry, PortfolioItem, Service, TeamMember


class CriticalRouteSmokeTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.staff_user = User.objects.create_user(
            username='smoke_staff',
            email='smoke_staff@example.test',
            password='SmokeTestPassword!123',
            is_staff=True,
        )
        self.regular_user = User.objects.create_user(
            username='smoke_user',
            email='smoke_user@example.test',
            password='SmokeTestPassword!123',
            is_staff=False,
        )
        self.service = Service.objects.create(
            id='srv-smoke',
            title='Smoke Test Service',
            category='Engineering',
            description='Baseline smoke test service',
            bullets=['Item 1'],
            active=True,
        )
        self.portfolio = PortfolioItem.objects.create(
            id='proj-smoke',
            title='Smoke Case Study',
            client='Test Corp',
            category='AI',
            metric='99%',
            description='Baseline smoke test project',
            tags=['Python'],
        )
        self.member = TeamMember.objects.create(
            id='team-smoke',
            name='Smoke Engineer',
            role='Engineer',
            department='Engineering',
            status='Active',
        )

    def test_public_health_and_version_endpoints(self):
        health = self.client.get('/api/health/')
        self.assertEqual(health.status_code, status.HTTP_200_OK)
        self.assertEqual(health.data.get('status'), 'healthy')

        version = self.client.get('/api/app-version/?platform=web')
        self.assertEqual(version.status_code, status.HTTP_200_OK)
        self.assertEqual(version.data.get('platform'), 'web')

    def test_public_read_only_cms_routes(self):
        for path in ('/api/services/', '/api/portfolio/', '/api/team/', '/api/settings/'):
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, status.HTTP_200_OK, f'Failed GET {path}')

    def test_protected_admin_routes_reject_anonymous_and_non_staff(self):
        protected = (
            '/api/inquiries/',
            '/api/admin/stats/',
            '/api/audit-logs/',
            '/api/newsletter/',
            '/api/crashes/',
        )
        for path in protected:
            anon_resp = self.client.get(path)
            self.assertIn(
                anon_resp.status_code,
                (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN),
                f'Anonymous GET {path} unexpectedly allowed ({anon_resp.status_code})',
            )

        self.client.force_authenticate(user=self.regular_user)
        for path in protected:
            user_resp = self.client.get(path)
            self.assertEqual(
                user_resp.status_code,
                status.HTTP_403_FORBIDDEN,
                f'Non-staff GET {path} unexpectedly returned {user_resp.status_code}',
            )

    def test_staff_can_access_admin_stats_and_inquiries_and_audit_logs(self):
        self.client.force_authenticate(user=self.staff_user)

        stats = self.client.get('/api/admin/stats/')
        self.assertEqual(stats.status_code, status.HTTP_200_OK)
        self.assertIn('kpis', stats.data)
        self.assertEqual(stats.data['kpis']['activeServices'], 1)
        self.assertEqual(stats.data['kpis']['portfolioProjects'], 1)
        self.assertEqual(stats.data['kpis']['teamMembers'], 1)

        inquiries = self.client.get('/api/inquiries/')
        self.assertEqual(inquiries.status_code, status.HTTP_200_OK)

        logs = self.client.get('/api/audit-logs/')
        self.assertEqual(logs.status_code, status.HTTP_200_OK)

    @patch('core.views.send_inquiry_emails_async')
    def test_public_inquiry_submission_creates_record_and_audit_log(self, mock_email):
        payload = {
            'name': 'Test Prospect',
            'email': 'prospect@example.test',
            'phone': '+1 555 0100',
            'company': 'Acme Test',
            'service': 'AI Agents',
            'budget': '$1,000 - $3,000',
            'project_brief': 'Smoke test project inquiry description.',
            'source': 'Contact Page Form',
            # Attempt privilege escalation on public POST
            'status': 'Closed / Won',
            'priority': 'Urgent',
        }
        resp = self.client.post('/api/inquiries/', payload, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Inquiry.objects.count(), 1)

        created = Inquiry.objects.first()
        self.assertEqual(created.status, 'New')
        self.assertEqual(created.priority, 'Medium')
        self.assertTrue(AuditLog.objects.filter(action='New Inquiry Created').exists())
        mock_email.assert_called_once()

    def test_staff_jwt_login_succeeds_and_non_staff_is_rejected(self):
        non_staff = self.client.post(
            '/api/auth/login/',
            {'username': 'smoke_user', 'password': 'SmokeTestPassword!123'},
            format='json',
        )
        self.assertEqual(non_staff.status_code, status.HTTP_401_UNAUTHORIZED)

        staff = self.client.post(
            '/api/auth/login/',
            {'username': 'smoke_staff', 'password': 'SmokeTestPassword!123'},
            format='json',
        )
        self.assertEqual(staff.status_code, status.HTTP_200_OK)
        self.assertIn('access', staff.data)
        self.assertIn('refresh', staff.data)

    def test_cms_write_blocked_for_anonymous_and_allowed_for_staff(self):
        anon_post = self.client.post(
            '/api/services/',
            {
                'id': 'srv-anon',
                'title': 'Unauthorized Service',
                'category': 'Hack',
                'description': 'Should fail',
                'bullets': [],
            },
            format='json',
        )
        self.assertIn(
            anon_post.status_code,
            (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN),
        )

        self.client.force_authenticate(user=self.staff_user)
        staff_patch = self.client.patch(
            f'/api/services/{self.service.id}/',
            {'active': False},
            format='json',
        )
        self.assertEqual(staff_patch.status_code, status.HTTP_200_OK)
        self.service.refresh_from_db()
        self.assertFalse(self.service.active)
