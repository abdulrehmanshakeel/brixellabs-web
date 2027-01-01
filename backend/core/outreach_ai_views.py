"""
Outreach AI Integration API views (CRM Admin only).
- Refuses to store any API key/secret/token in database.
- Shows masked env readiness, provider choices, privacy controls, and daily usage.
"""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .crm_permissions import HasOutreachSectionAccess
from .crm_settings_audit_views import _has_forbidden_secret_key
from .models import OutreachEmailThread, OutreachProspect
from .outreach_ai_service import (
    AIError,
    SUPPORTED_AI_PROVIDERS,
    VALID_TASK_TYPES,
    get_ai_env_status,
    get_daily_ai_usage_count,
    load_ai_config,
    run_ai_task,
    save_ai_config,
)
from .outreach_utils import record_outreach_audit


class OutreachAIConfigView(APIView):
    outreach_section = 'ai'
    permission_classes = [HasOutreachSectionAccess]

    def get(self, request):
        cfg = load_ai_config()
        return Response({
            'config': cfg,
            'environment': get_ai_env_status(),
            'supported_providers': SUPPORTED_AI_PROVIDERS,
            'task_types': list(VALID_TASK_TYPES),
            'daily_usage': {'used': get_daily_ai_usage_count(), 'limit': cfg['daily_call_limit']},
        })

    def put(self, request):
        return self._save(request)

    def patch(self, request):
        return self._save(request)

    def _save(self, request):
        payload = request.data if isinstance(request.data, dict) else {}
        bad = _has_forbidden_secret_key(payload)
        if not bad:
            for k in payload.keys():
                if any(tok in str(k).lower() for tok in ('api_key', 'secret', 'token', 'password', 'bearer')):
                    bad = k
                    break
        if bad:
            return Response(
                {'detail': f"Refused to store sensitive key '{bad}' in database. Configure AI keys in environment variables only."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        valid_providers = {p['id'] for p in SUPPORTED_AI_PROVIDERS}
        cfg = load_ai_config()
        if 'provider' in payload:
            p = str(payload['provider']).strip().lower()
            if p not in valid_providers:
                return Response({'detail': f"Unsupported provider '{p}'."}, status=status.HTTP_400_BAD_REQUEST)
            cfg['provider'] = p
        if 'enabled' in payload:
            cfg['enabled'] = bool(payload['enabled'])
        if 'allow_mailbox_upload' in payload:
            cfg['allow_mailbox_upload'] = bool(payload['allow_mailbox_upload'])
        if 'daily_call_limit' in payload:
            cfg['daily_call_limit'] = max(1, min(int(payload['daily_call_limit']), 1000))
        if 'timeout_seconds' in payload:
            cfg['timeout_seconds'] = max(2, min(int(payload['timeout_seconds']), 30))
        if 'max_retries' in payload:
            cfg['max_retries'] = max(0, min(int(payload['max_retries']), 2))

        saved = save_ai_config(cfg)
        record_outreach_audit(
            'ai_config_updated',
            f"AI config updated: provider={saved['provider']}, enabled={saved['enabled']}, allow_mailbox_upload={saved['allow_mailbox_upload']}.",
            actor=request.user.username,
        )
        return Response({'config': saved, 'environment': get_ai_env_status()})


class OutreachAIRunView(APIView):
    outreach_section = 'ai'
    permission_classes = [HasOutreachSectionAccess]

    def post(self, request):
        data = request.data if isinstance(request.data, dict) else {}
        task_type = str(data.get('task_type') or '').strip()
        prospect = OutreachProspect.objects.filter(pk=data.get('prospect_id')).first() if data.get('prospect_id') else None
        thread = OutreachEmailThread.objects.filter(pk=data.get('thread_id')).first() if data.get('thread_id') else None
        try:
            res = run_ai_task(
                task_type=task_type,
                prospect=prospect,
                thread=thread,
                actor=request.user.username,
                use_external_provider=bool(data.get('use_external_provider', False)),
                allow_mailbox_upload_override=bool(data.get('allow_mailbox_upload', False)),
            )
        except AIError as exc:
            return Response({'detail': str(exc)}, status=exc.http_status)
        return Response(res)

