"""
Outreach Email Accounts Settings API (CRM Admin only).
- Zero database migration: stores NON-SECRET account metadata in SiteSetting['outreach_email_accounts'].
- Strictly rejects any password, API key, token, or client_secret in request payloads.
- Truthfully distinguishes SMTP (outgoing-only) vs HTTPS APIs (Resend/Brevo) vs OAuth APIs (Gmail/Graph).
- Test Connection performs a non-sending config/readiness check (never sends real mail).
- Token Refresh never fakes success when OAuth credentials are not configured.
"""

import os
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .crm_permissions import HasOutreachSectionAccess
from .crm_settings_audit_views import _has_forbidden_secret_key
from .crm_views import _get_client_ip
from .emails import get_email_integration_status
from .models import AuditLog, OutreachSuppression, SiteSetting
from .serializers import EMAIL_REGEX, sanitize_text

ACCOUNTS_SETTING_KEY = 'outreach_email_accounts'

SUPPORTED_PROVIDERS = [
    {
        'id': 'resend',
        'label': 'Resend HTTPS API',
        'auth_method': 'API key (environment variable)',
        'outgoing_sending': True,
        'incoming_sync': False,
        'delivery_webhooks': True,
        'required_env_vars': ['RESEND_API_KEY', 'DEFAULT_FROM_EMAIL'],
        'required_oauth_scopes': [],
        'plan_limitations': 'Free tier limits monthly/daily volume; requires verified custom domain (SPF + DKIM + DMARC) for non-sandbox recipients. Inbound/replies need separate routing or webhook.',
        'setup_steps': [
            'Verify a custom sending domain/subdomain (e.g. mail.brixellabs.com) with SPF, DKIM, and DMARC DNS records.',
            'Generate a sandbox/restricted API key in Resend and set RESEND_API_KEY + DEFAULT_FROM_EMAIL in Vercel/env.',
            'Optionally configure signed delivery/bounce webhooks using webhook_security.py.',
        ],
    },
    {
        'id': 'brevo',
        'label': 'Brevo HTTPS API',
        'auth_method': 'API key (environment variable)',
        'outgoing_sending': True,
        'incoming_sync': False,
        'delivery_webhooks': True,
        'required_env_vars': ['BREVO_API_KEY', 'DEFAULT_FROM_EMAIL'],
        'required_oauth_scopes': [],
        'plan_limitations': 'Free tier caps daily sends; requires verified sender/domain. Inbound replies require separate inbound parse or mailbox API.',
        'setup_steps': [
            'Verify sender domain (SPF/DKIM/DMARC) in Brevo.',
            'Set BREVO_API_KEY and DEFAULT_FROM_EMAIL in environment variables (never in DB/UI).',
            'Configure webhook endpoint for delivered/bounced/blocked events.',
        ],
    },
    {
        'id': 'google_oauth',
        'label': 'Google Workspace / Gmail API (OAuth 2.0)',
        'auth_method': 'OAuth 2.0 (provider-approved credentials)',
        'outgoing_sending': True,
        'incoming_sync': True,
        'delivery_webhooks': False,
        'required_env_vars': ['GOOGLE_OAUTH_CLIENT_ID', 'GOOGLE_OAUTH_CLIENT_SECRET', 'GOOGLE_OAUTH_REDIRECT_URI'],
        'required_oauth_scopes': [
            'https://www.googleapis.com/auth/gmail.send',
            'https://www.googleapis.com/auth/gmail.readonly',
        ],
        'plan_limitations': 'Restricted scopes require Google Cloud OAuth verification for production multi-user access; daily send caps apply (lower on personal @gmail.com; avoid cold blasts on primary mailbox).',
        'setup_steps': [
            'Create an OAuth 2.0 Client in Google Cloud Console with Gmail API enabled.',
            'Approve consent screen & exact redirect URI; store client ID/secret in environment variables.',
            'Encrypt refresh tokens at rest in a dedicated secret store before enabling live sync.',
        ],
    },
    {
        'id': 'microsoft_graph',
        'label': 'Microsoft 365 / Graph API (OAuth 2.0)',
        'auth_method': 'OAuth 2.0 (Entra ID / Azure app registration)',
        'outgoing_sending': True,
        'incoming_sync': True,
        'delivery_webhooks': False,
        'required_env_vars': ['MS_GRAPH_CLIENT_ID', 'MS_GRAPH_CLIENT_SECRET', 'MS_GRAPH_TENANT_ID'],
        'required_oauth_scopes': ['Mail.Send', 'Mail.Read', 'offline_access'],
        'plan_limitations': 'Requires Microsoft 365 business mailbox and tenant admin consent for restricted scopes; subject to Exchange Online sending limits.',
        'setup_steps': [
            'Register an app in Microsoft Entra ID with Mail.Send, Mail.Read, and offline_access permissions.',
            'Grant admin consent and store client ID, secret, and tenant ID in environment variables.',
            'Configure Graph change notifications or scheduled delta sync for inbound replies.',
        ],
    },
    {
        'id': 'smtp',
        'label': 'Standard SMTP (+ separate IMAP required for inbox)',
        'auth_method': 'SMTP username / app password (environment variable)',
        'outgoing_sending': True,
        'incoming_sync': False,
        'delivery_webhooks': False,
        'required_env_vars': ['EMAIL_BACKEND', 'EMAIL_HOST', 'EMAIL_PORT', 'EMAIL_USE_TLS', 'EMAIL_HOST_USER', 'EMAIL_HOST_PASSWORD'],
        'required_oauth_scopes': [],
        'plan_limitations': 'SMTP alone ONLY sends outgoing mail — it CANNOT read/sync incoming replies or verify downstream inbox delivery/bounces. Personal Gmail SMTP risks rate limits/suspension for outreach.',
        'setup_steps': [
            'Keep SMTP strictly for low-volume transactional notifications unless a dedicated business SMTP relay is approved.',
            'For inbox sync, pair with an approved IMAP server (IMAP_HOST, IMAP_PORT, IMAP_USER, IMAP_PASSWORD) or switch to Gmail/Graph OAuth.',
        ],
    },
]

DEFAULT_ACCOUNT_CONFIG = {
    'account_label': 'Primary Outreach Account',
    'provider': 'none',
    'connection_status': 'not_configured',  # not_configured | env_configured | sandbox_only | disconnected
    'sandbox_mode': True,
    'outgoing_enabled': False,
    'incoming_enabled': False,
    'sender_name': 'BrixelLabs Engineering',
    'sender_email': '',
    'reply_to_email': 'brixellabs@gmail.com',
    'signature_text': 'BrixelLabs Engineering & AI Studio\nhttps://www.brixellabs.com/',
    'domain_auth': {
        'domain': '',
        'spf': 'not_checked',
        'dkim': 'not_checked',
        'dmarc': 'not_checked',
    },
    'last_tested_at': None,
    'last_test_result': '',
    'disconnected_at': None,
}

DOMAIN_AUTH_VALUES = ('not_checked', 'configured_externally', 'missing', 'verified_externally')
PROVIDER_IDS = {p['id'] for p in SUPPORTED_PROVIDERS} | {'none'}


def _env_readiness():
    em = get_email_integration_status()
    google_oauth = bool(
        (os.environ.get('GOOGLE_OAUTH_CLIENT_ID') or '').strip()
        and (os.environ.get('GOOGLE_OAUTH_CLIENT_SECRET') or '').strip()
    )
    ms_graph = bool(
        (os.environ.get('MS_GRAPH_CLIENT_ID') or '').strip()
        and (os.environ.get('MS_GRAPH_CLIENT_SECRET') or '').strip()
        and (os.environ.get('MS_GRAPH_TENANT_ID') or '').strip()
    )
    imap_configured = bool(
        (os.environ.get('IMAP_HOST') or '').strip()
        and (os.environ.get('IMAP_USER') or '').strip()
        and (os.environ.get('IMAP_PASSWORD') or '').strip()
    )
    sending_enabled = os.environ.get('OUTREACH_SENDING_ENABLED', 'false').strip().lower() in ('true', '1', 'yes')
    return {
        'detected_outgoing_provider': em.get('provider') or 'none',
        'detected_outgoing_configured': bool(em.get('configured')),
        'detected_outgoing_host': em.get('host') or '',
        'detected_outgoing_sender': em.get('sender') or '',
        'supports_delivery_webhooks': bool(em.get('supports_delivery_events')),
        'smtp_cannot_sync_inbox': (em.get('provider') == 'smtp'),
        'imap_configured': imap_configured,
        'google_oauth_configured': google_oauth,
        'ms_graph_configured': ms_graph,
        'incoming_sync_available': imap_configured or google_oauth or ms_graph,
        'outreach_sending_enabled': sending_enabled,
        'reason': em.get('reason') or '',
        'credentials_masked': True,
    }


def _load_account():
    row = SiteSetting.objects.filter(pk=ACCOUNTS_SETTING_KEY).first()
    stored = row.value if (row and isinstance(row.value, dict)) else {}
    merged = {**DEFAULT_ACCOUNT_CONFIG, **stored}
    da = stored.get('domain_auth') if isinstance(stored.get('domain_auth'), dict) else {}
    merged['domain_auth'] = {**DEFAULT_ACCOUNT_CONFIG['domain_auth'], **da}
    return merged, (row.updated_at.isoformat() if row and row.updated_at else None)


def _save_account(data):
    obj, _ = SiteSetting.objects.update_or_create(
        key=ACCOUNTS_SETTING_KEY,
        defaults={
            'value': data,
            'description': 'Non-secret Outreach email account metadata (credentials remain in environment variables only).',
        },
    )
    return obj.updated_at.isoformat()


def _compute_effective_status(account, env):
    status_val = account['connection_status']
    if status_val == 'disconnected':
        return 'disconnected'
    if env['detected_outgoing_configured']:
        return 'sandbox_only' if account['sandbox_mode'] else 'env_configured'
    return 'not_configured'


class OutreachEmailAccountsView(APIView):
    """Get or update non-secret Outreach email account settings (CRM Admin only)."""

    outreach_section = 'settings'
    permission_classes = [HasOutreachSectionAccess]

    def get(self, request):
        account, updated_at = _load_account()
        env = _env_readiness()
        effective_status = _compute_effective_status(account, env)
        return Response({
            'account': {**account, 'effective_status': effective_status},
            'updated_at': updated_at,
            'environment': env,
            'supported_providers': SUPPORTED_PROVIDERS,
            'suppressions_count': OutreachSuppression.objects.filter(is_active=True).count(),
            'requires_user_approval_before_live_send': True,
        })

    def put(self, request):
        return self._update(request)

    def patch(self, request):
        return self._update(request)

    def _update(self, request):
        payload = request.data if isinstance(request.data, dict) else {}
        bad_secret = _has_forbidden_secret_key(payload)
        if not bad_secret:
            # Also catch client_secret / oauth_token / app_password variants
            for k in payload.keys():
                kl = str(k).lower()
                if any(tok in kl for tok in ('client_secret', 'app_password', 'oauth_token', 'imap_password', 'bearer')):
                    bad_secret = k
                    break
        if bad_secret:
            return Response(
                {'detail': f"Refused to store sensitive credential field '{bad_secret}' in database. Configure secrets in environment variables only."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        current, _ = _load_account()
        updated = {**current, 'domain_auth': {**current['domain_auth']}}

        if 'account_label' in payload:
            updated['account_label'] = sanitize_text(payload['account_label'], 128) or 'Primary Outreach Account'
        if 'provider' in payload:
            prov = str(payload['provider'] or 'none').strip().lower()
            if prov not in PROVIDER_IDS:
                return Response({'detail': f"Unsupported provider '{prov}'."}, status=status.HTTP_400_BAD_REQUEST)
            updated['provider'] = prov
        if 'sender_name' in payload:
            updated['sender_name'] = sanitize_text(payload['sender_name'], 128)
        for email_field in ('sender_email', 'reply_to_email'):
            if email_field in payload:
                val = str(payload[email_field] or '').strip().lower()
                if val and ('\r' in val or '\n' in val or not EMAIL_REGEX.match(val)):
                    return Response({'detail': f"Invalid {email_field} address."}, status=status.HTTP_400_BAD_REQUEST)
                updated[email_field] = val
        if 'signature_text' in payload:
            updated['signature_text'] = str(payload['signature_text'] or '')[:2000]
        for bool_field in ('sandbox_mode', 'outgoing_enabled', 'incoming_enabled'):
            if bool_field in payload:
                if not isinstance(payload[bool_field], bool):
                    return Response({'detail': f"'{bool_field}' must be a boolean."}, status=status.HTTP_400_BAD_REQUEST)
                updated[bool_field] = payload[bool_field]

        if 'domain_auth' in payload and isinstance(payload['domain_auth'], dict):
            da = payload['domain_auth']
            if 'domain' in da:
                updated['domain_auth']['domain'] = sanitize_text(da['domain'], 255).lower()
            for rec in ('spf', 'dkim', 'dmarc'):
                if rec in da:
                    val = str(da[rec] or 'not_checked').strip().lower()
                    if val not in DOMAIN_AUTH_VALUES:
                        return Response({'detail': f"Invalid {rec} status '{val}'."}, status=status.HTTP_400_BAD_REQUEST)
                    updated['domain_auth'][rec] = val

        env = _env_readiness()
        # Reconnecting after disconnect NEVER fakes configured status when env credentials are absent
        if updated['connection_status'] == 'disconnected' and (updated['outgoing_enabled'] or updated['incoming_enabled']):
            has_real_creds = (
                (updated['outgoing_enabled'] and env['detected_outgoing_configured'])
                or (updated['incoming_enabled'] and env['incoming_sync_available'])
            )
            if has_real_creds:
                updated['connection_status'] = 'sandbox_only' if updated['sandbox_mode'] else 'env_configured'
            else:
                updated['connection_status'] = 'not_configured'
            updated['disconnected_at'] = None

        updated_at = _save_account(updated)
        AuditLog.objects.create(
            action='Outreach Email Account Updated',
            details=f"Provider={updated['provider']}, sandbox={updated['sandbox_mode']}, outgoing={updated['outgoing_enabled']}, incoming={updated['incoming_enabled']} by {request.user.username}.",
            user=request.user.username,
            ip_address=_get_client_ip(request),
        )
        return Response({
            'account': {**updated, 'effective_status': _compute_effective_status(updated, env)},
            'updated_at': updated_at,
            'environment': env,
        })


class OutreachEmailAccountTestView(APIView):
    """
    Non-sending sandbox readiness test.
    Verifies environment configuration, sender format, domain auth notes, and
    capability warnings WITHOUT dispatching any real email.
    """

    outreach_section = 'settings'
    permission_classes = [HasOutreachSectionAccess]

    def post(self, request):
        account, _ = _load_account()
        env = _env_readiness()
        warnings = []
        checks = []

        checks.append({
            'check': 'Outgoing credentials present in environment',
            'passed': env['detected_outgoing_configured'],
            'detail': env['reason'],
        })
        sender = account['sender_email'] or env['detected_outgoing_sender']
        sender_ok = bool(sender and EMAIL_REGEX.match(sender))
        checks.append({
            'check': 'Sender email format valid',
            'passed': sender_ok,
            'detail': sender or 'No sender email set yet.',
        })
        if sender and sender.endswith('@gmail.com'):
            warnings.append('Personal @gmail.com sender detected. Use a verified custom business domain (SPF/DKIM/DMARC) for Outreach.')
        if env['smtp_cannot_sync_inbox']:
            warnings.append('SMTP supports outgoing mail only — it cannot sync incoming replies or track inbox bounces.')
        if not env['incoming_sync_available']:
            warnings.append('Incoming inbox sync is not configured (requires IMAP or Gmail/Graph OAuth credentials).')
        if account['connection_status'] == 'disconnected':
            warnings.append('Account metadata is currently marked disconnected. Re-enable outgoing/incoming after approving credentials.')
        if not env['outreach_sending_enabled']:
            warnings.append('OUTREACH_SENDING_ENABLED kill-switch is OFF (safe default). Real sending stays blocked.')

        all_ok = env['detected_outgoing_configured'] and sender_ok
        summary = (
            'Configuration check passed (no real email sent).'
            if all_ok
            else 'Configuration incomplete — review failed checks below (no real email sent).'
        )

        account['last_tested_at'] = timezone.now().isoformat()
        account['last_test_result'] = summary
        _save_account(account)

        AuditLog.objects.create(
            action='Outreach Email Account Tested',
            details=f"Non-sending readiness test ({'PASS' if all_ok else 'INCOMPLETE'}) by {request.user.username}.",
            user=request.user.username,
            ip_address=_get_client_ip(request),
        )
        return Response({
            'passed': all_ok,
            'email_sent': False,
            'summary': summary,
            'checks': checks,
            'warnings': warnings,
            'tested_at': account['last_tested_at'],
        })


class OutreachEmailAccountDisconnectView(APIView):
    """Safely marks email account metadata disconnected without touching env vars."""

    outreach_section = 'settings'
    permission_classes = [HasOutreachSectionAccess]

    def post(self, request):
        account, _ = _load_account()
        account['connection_status'] = 'disconnected'
        account['outgoing_enabled'] = False
        account['incoming_enabled'] = False
        account['disconnected_at'] = timezone.now().isoformat()
        _save_account(account)
        AuditLog.objects.create(
            action='Outreach Email Account Disconnected',
            details=f"Outreach email account marked disconnected by {request.user.username} (env vars unchanged).",
            user=request.user.username,
            ip_address=_get_client_ip(request),
        )
        return Response({
            'disconnected': True,
            'account': {**account, 'effective_status': 'disconnected'},
            'note': 'Account disconnected in Outreach metadata. Environment variables remain untouched.',
        })


class OutreachEmailAccountRefreshTokenView(APIView):
    """Truthfully reports OAuth token refresh availability (never fakes a refresh)."""

    outreach_section = 'settings'
    permission_classes = [HasOutreachSectionAccess]

    def post(self, request):
        env = _env_readiness()
        if not (env['google_oauth_configured'] or env['ms_graph_configured']):
            return Response(
                {
                    'refreshed': False,
                    'detail': 'No OAuth provider (Google Gmail API or Microsoft Graph) is configured in environment variables. Approve and add provider-issued OAuth credentials first.',
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(
            {
                'refreshed': False,
                'detail': 'OAuth client variables detected, but interactive user consent / token exchange is not yet completed. Re-authorize via the provider consent flow before refreshing tokens.',
            },
            status=status.HTTP_409_CONFLICT,
        )

