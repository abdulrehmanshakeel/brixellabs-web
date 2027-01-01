import os
import json
import logging
import urllib.request
import urllib.parse

logger = logging.getLogger(__name__)
from rest_framework import viewsets, status, permissions
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.decorators import action
from rest_framework_simplejwt.tokens import RefreshToken
from django.contrib.auth import authenticate
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.http import HttpResponse
from django.utils import timezone
from django.utils.dateparse import parse_date
import csv
import io
import uuid

from .models import (
    Inquiry, InquiryReply, CRMLead, CRMEmailLog, Service, PortfolioItem, TeamMember, SiteSetting,
    AuditLog, NewsletterSubscriber, CrashReport, AppVersion, Admin2FA
)
from django.conf import settings
from .serializers import (
    InquirySerializer,
    InquiryDetailSerializer,
    InquiryTriageUpdateSerializer,
    InquiryReplySerializer,
    InquiryReplyInputSerializer,
    CRMLeadSerializer,
    ServiceSerializer,
    PortfolioItemSerializer,
    TeamMemberSerializer,
    SiteSettingSerializer,
    AuditLogSerializer,
    NewsletterSubscriberSerializer,
    CrashReportSerializer,
    AppVersionSerializer
)
from .permissions import (
    IsAdminOrReadOnly,
    IsCRMAdminUser,
    InquiryPermission,
    IsStrictStaffUser,
    NewsletterPermission,
)
from .crm_permissions import resolve_crm_role
from .emails import (
    get_email_integration_status,
    send_inquiry_emails_async,
    send_inquiry_reply,
    send_newsletter_welcome_async,
)
from .two_factor import (
    generate_base32_secret, 
    generate_backup_codes, 
    verify_totp_code, 
    format_otpauth_uri
)
from .cache_utils import (
    CACHE_KEY_SERVICES,
    CACHE_KEY_PORTFOLIO,
    CACHE_KEY_TEAM,
    CACHE_KEY_SETTINGS,
    CACHE_KEY_ADMIN_STATS,
    CACHE_KEY_APP_VERSION,
    CACHE_TTL_PUBLIC,
    CACHE_TTL_STATS,
    CACHE_TTL_VERSION,
    get_or_set_cached_data,
    invalidate_cache,
    get_cache_metrics,
    reset_cache_metrics
)
import hashlib


def _csv_safe(value):
    """Neutralize spreadsheet formula injection (CWE-1236) in exported CSV cells."""
    text = str(value if value is not None else '')
    dangerous = ('=', '+', '-', '@', '\t', '\r')
    stripped = text.lstrip(' ')
    if text and (text[0] in dangerous or (stripped and stripped[0] in dangerous)):
        return "'" + text
    return text


def _get_request_ip(request):
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
    if forwarded:
        return forwarded.split(',')[0].strip() or None
    return request.META.get('REMOTE_ADDR')


class InquiryViewSet(viewsets.ModelViewSet):
    """
    API endpoint for managing client consultation requests, messages, and contact leads.
    Protected by honeypot anti-spam check, Cloudflare Turnstile, throttling, input sanitization,
    and server-side CRM RBAC.
    """
    queryset = Inquiry.objects.select_related('crm_lead').annotate(_reply_count=Count('replies'))
    serializer_class = InquirySerializer
    permission_classes = [InquiryPermission]
    throttle_scope = 'inquiry_create'

    ALLOWED_SORTS = {
        'created_at': 'created_at',
        '-created_at': '-created_at',
        'updated_at': 'updated_at',
        '-updated_at': '-updated_at',
        'name': 'name',
        '-name': '-name',
        'status': 'status',
        '-status': '-status',
        'priority': 'priority',
        '-priority': '-priority',
        'is_read': 'is_read',
        '-is_read': '-is_read',
    }

    def get_serializer_class(self):
        if self.action == 'retrieve':
            return InquiryDetailSerializer
        if self.action in ('update', 'partial_update'):
            return InquiryTriageUpdateSerializer
        return InquirySerializer

    def get_throttles(self):
        # Apply strict public creation throttle only on anonymous POST create
        if self.action == 'create':
            return super().get_throttles()
        return []

    def get_queryset(self):
        qs = Inquiry.objects.select_related('crm_lead').annotate(_reply_count=Count('replies'))
        if self.action != 'list':
            # Allow detail/restore actions on soft-deleted rows only for CRM Admin
            role = resolve_crm_role(self.request.user)
            if role != 'admin':
                qs = qs.filter(is_deleted=False)
            return qs

        params = self.request.query_params
        role = resolve_crm_role(self.request.user)

        deleted_filter = (params.get('deleted') or 'false').strip().lower()
        if role == 'admin':
            if deleted_filter == 'true':
                qs = qs.filter(is_deleted=True)
            elif deleted_filter == 'all':
                pass
            else:
                qs = qs.filter(is_deleted=False)
        else:
            qs = qs.filter(is_deleted=False)

        search = (params.get('q') or params.get('search') or '').strip()
        if search:
            qs = qs.filter(
                Q(id__icontains=search)
                | Q(name__icontains=search)
                | Q(email__icontains=search)
                | Q(company__icontains=search)
                | Q(phone__icontains=search)
                | Q(country__icontains=search)
                | Q(service__icontains=search)
                | Q(budget__icontains=search)
                | Q(project_brief__icontains=search)
                | Q(source__icontains=search)
            )

        status_filter = (params.get('status') or '').strip()
        if status_filter and status_filter.lower() != 'all':
            qs = qs.filter(status__iexact=status_filter)

        archived_filter = (params.get('archived') or '').strip().lower()
        if archived_filter == 'true':
            qs = qs.filter(Q(status__iexact='Archived') | Q(archived_at__isnull=False))
        elif archived_filter == 'false':
            qs = qs.exclude(Q(status__iexact='Archived') | Q(archived_at__isnull=False))

        read_filter = (params.get('read') or '').strip().lower()
        if read_filter == 'read':
            qs = qs.filter(is_read=True)
        elif read_filter == 'unread':
            qs = qs.filter(is_read=False)

        converted_filter = (params.get('converted') or '').strip().lower()
        if converted_filter == 'true':
            qs = qs.filter(crm_lead__isnull=False)
        elif converted_filter == 'false':
            qs = qs.filter(crm_lead__isnull=True)

        priority_filter = (params.get('priority') or '').strip()
        if priority_filter and priority_filter.lower() != 'all':
            qs = qs.filter(priority__iexact=priority_filter)

        source_filter = (params.get('source') or '').strip()
        if source_filter and source_filter.lower() != 'all':
            qs = qs.filter(source__iexact=source_filter)

        service_filter = (params.get('service') or '').strip()
        if service_filter and service_filter.lower() != 'all':
            qs = qs.filter(service__icontains=service_filter)

        date_from = parse_date((params.get('date_from') or '').strip())
        if date_from:
            qs = qs.filter(created_at__date__gte=date_from)

        date_to = parse_date((params.get('date_to') or '').strip())
        if date_to:
            qs = qs.filter(created_at__date__lte=date_to)

        sort_key = (params.get('sort') or params.get('ordering') or '-created_at').strip()
        qs = qs.order_by(self.ALLOWED_SORTS.get(sort_key, '-created_at'))
        return qs

    def _get_summary_counts(self, user):
        role = resolve_crm_role(user)
        active_qs = Inquiry.objects.filter(is_deleted=False)
        return {
            'total': active_qs.count(),
            'unread': active_qs.filter(is_read=False).count(),
            'new': active_qs.filter(status__iexact='New').count(),
            'archived': active_qs.filter(Q(status__iexact='Archived') | Q(archived_at__isnull=False)).count(),
            'converted': active_qs.filter(crm_lead__isnull=False).count(),
            'deleted': Inquiry.objects.filter(is_deleted=True).count() if role == 'admin' else 0,
        }

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        page_param = request.query_params.get('page')
        page_size_param = request.query_params.get('page_size')

        if page_param is None and page_size_param is None:
            serializer = self.get_serializer(queryset, many=True)
            return Response(serializer.data)

        try:
            page = max(1, int(page_param or 1))
        except (TypeError, ValueError):
            page = 1

        try:
            page_size = min(100, max(1, int(page_size_param or 15)))
        except (TypeError, ValueError):
            page_size = 15

        total_count = queryset.count()
        total_pages = max(1, (total_count + page_size - 1) // page_size)
        if page > total_pages:
            page = total_pages
        offset = (page - 1) * page_size
        items = queryset[offset:offset + page_size]
        serializer = self.get_serializer(items, many=True)

        return Response({
            'count': total_count,
            'page': page,
            'page_size': page_size,
            'total_pages': total_pages,
            'next': page + 1 if page < total_pages else None,
            'previous': page - 1 if page > 1 else None,
            'summary': self._get_summary_counts(request.user),
            'results': serializer.data,
        })

    def create(self, request, *args, **kwargs):
        # Server-side honeypot spam protection
        honeypot_val = (
            request.data.get('_hp_check')
            or request.data.get('honeypot')
            or ''
        )
        if str(honeypot_val).strip():
            AuditLog.objects.create(
                action="Spam Inquiry Blocked",
                details="Public inquiry rejected by server-side honeypot check.",
                user="AntiSpamGuard",
                ip_address=_get_request_ip(request),
            )
            return Response(
                {"error": "Submission could not be accepted."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        turnstile_secret = os.environ.get('CLOUDFLARE_TURNSTILE_SECRET_KEY')
        turnstile_token = str(
            request.data.get('turnstile_token') or request.data.get('cf_turnstile_response') or ''
        ).strip()

        # If server has Cloudflare Turnstile Secret Key configured, verify token with Cloudflare
        if turnstile_secret:
            is_debug = bool(getattr(settings, 'DEBUG', False))
            placeholder_tokens = {'cf-turnstile-verified-token', 'cf-fallback-token', 'cf-offline-token'}
            if not is_debug and (not turnstile_token or turnstile_token in placeholder_tokens or turnstile_token.startswith('cf-')):
                return Response(
                    {"error": "Valid Cloudflare bot detection challenge token required."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if turnstile_token and not (is_debug and turnstile_token.startswith('cf-')):
                try:
                    cf_url = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
                    post_data = urllib.parse.urlencode({
                        'secret': turnstile_secret,
                        'response': turnstile_token,
                        'remoteip': _get_request_ip(request)
                    }).encode('utf-8')

                    req = urllib.request.Request(
                        cf_url,
                        data=post_data,
                        headers={'User-Agent': 'BrixelLabs-Turnstile-Verification'}
                    )
                    with urllib.request.urlopen(req, timeout=5) as resp:
                        verification = json.loads(resp.read().decode('utf-8'))
                        if not verification.get('success', False):
                            return Response(
                                {"error": "Cloudflare bot verification failed. Please refresh and try again."},
                                status=status.HTTP_403_FORBIDDEN
                            )
                except Exception as e:
                    logger.warning(f"Cloudflare verification warning: {e}")
                    if not is_debug:
                        return Response(
                            {"error": "Bot verification service is temporarily unavailable. Please try again."},
                            status=status.HTTP_503_SERVICE_UNAVAILABLE,
                        )

        return super().create(request, *args, **kwargs)

    def perform_create(self, serializer):
        inquiry = serializer.save()
        invalidate_cache(CACHE_KEY_ADMIN_STATS)
        AuditLog.objects.create(
            action="New Inquiry Created",
            details=f"Inquiry #{inquiry.id} from '{inquiry.name}' ({inquiry.company or inquiry.email}) via {inquiry.source}.",
            user="Public Client Lead",
            ip_address=_get_request_ip(self.request)
        )
        from .notifications_service import notify_role_users
        notify_role_users(
            ('admin', 'sales'),
            event_type='new_inquiry',
            title=f"New inquiry: {inquiry.name}",
            message=f"{inquiry.service or 'General inquiry'} from {inquiry.company or inquiry.email}.",
            severity='info',
            related_type='inquiry',
            related_id=inquiry.id,
            link_path=f"/admin/messages?inquiry={inquiry.id}",
            dedupe_key=f"new_inquiry:{inquiry.id}",
        )
        send_inquiry_emails_async(inquiry)
        from .automation_engine import enqueue_automation_event
        enqueue_automation_event(
            'inquiry_created', 'inquiry', inquiry.id,
            payload={
                'name': inquiry.name, 'email': inquiry.email,
                'company': inquiry.company, 'country': inquiry.country,
                'service': inquiry.service, 'budget': inquiry.budget,
                'source': inquiry.source, 'has_email': bool(inquiry.email),
                'ack_already_sent': True,
            },
            origin='public_inquiry',
        )

    def update(self, request, *args, **kwargs):
        instance = self.get_object()
        if instance.is_deleted:
            return Response(
                {'detail': 'Restore this inquiry from trash before modifying it.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        partial = kwargs.pop('partial', False)
        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        self.perform_update(serializer)
        return Response(InquiryDetailSerializer(instance).data, status=status.HTTP_200_OK)

    def perform_update(self, serializer):
        old_obj = self.get_object()
        new_status = serializer.validated_data.get('status', old_obj.status)
        extra_kwargs = {}
        if new_status == 'Archived' and old_obj.archived_at is None:
            extra_kwargs['archived_at'] = timezone.now()
        elif new_status != 'Archived' and old_obj.status == 'Archived':
            extra_kwargs['archived_at'] = None

        inquiry = serializer.save(**extra_kwargs)
        invalidate_cache(CACHE_KEY_ADMIN_STATS)
        user_name = self.request.user.username if self.request.user.is_authenticated else "Admin"
        AuditLog.objects.create(
            action="Inquiry Updated",
            details=f"Inquiry #{inquiry.id} updated. Status: '{inquiry.status}', Priority: '{inquiry.priority}'.",
            user=user_name,
            ip_address=_get_request_ip(self.request)
        )

    def destroy(self, request, *args, **kwargs):
        """Safe soft-delete: retains inquiry content & history for audit and restoration."""
        instance = self.get_object()
        if instance.is_deleted:
            return Response(
                {'detail': 'Inquiry is already in trash.', 'id': instance.id},
                status=status.HTTP_200_OK,
            )

        user_name = request.user.username if request.user.is_authenticated else "Admin"
        instance.is_deleted = True
        instance.deleted_at = timezone.now()
        instance.deleted_by = user_name
        instance.save(update_fields=['is_deleted', 'deleted_at', 'deleted_by', 'updated_at'])
        invalidate_cache(CACHE_KEY_ADMIN_STATS)

        AuditLog.objects.create(
            action="Inquiry Soft-Deleted",
            details=f"Inquiry #{instance.id} for '{instance.name}' moved to trash (recoverable).",
            user=user_name,
            ip_address=_get_request_ip(request)
        )
        return Response(
            {'detail': 'Inquiry moved to trash.', 'id': instance.id, 'is_deleted': True},
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=['post'], url_path='restore')
    def restore(self, request, pk=None):
        instance = self.get_object()
        if not instance.is_deleted:
            return Response(
                InquiryDetailSerializer(instance).data,
                status=status.HTTP_200_OK,
            )
        instance.is_deleted = False
        instance.deleted_at = None
        instance.deleted_by = ''
        instance.save(update_fields=['is_deleted', 'deleted_at', 'deleted_by', 'updated_at'])
        invalidate_cache(CACHE_KEY_ADMIN_STATS)

        AuditLog.objects.create(
            action="Inquiry Restored",
            details=f"Inquiry #{instance.id} for '{instance.name}' restored from trash.",
            user=request.user.username,
            ip_address=_get_request_ip(request)
        )
        return Response(InquiryDetailSerializer(instance).data, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'], url_path='read')
    def mark_read(self, request, pk=None):
        instance = self.get_object()
        if instance.is_deleted:
            return Response(
                {'detail': 'Restore this inquiry from trash before modifying it.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not instance.is_read:
            instance.is_read = True
            instance.read_at = timezone.now()
            instance.save(update_fields=['is_read', 'read_at', 'updated_at'])
            AuditLog.objects.create(
                action="Inquiry Marked Read",
                details=f"Inquiry #{instance.id} marked as read.",
                user=request.user.username,
                ip_address=_get_request_ip(request)
            )
        return Response(InquiryDetailSerializer(instance).data, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'], url_path='unread')
    def mark_unread(self, request, pk=None):
        instance = self.get_object()
        if instance.is_deleted:
            return Response(
                {'detail': 'Restore this inquiry from trash before modifying it.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if instance.is_read:
            instance.is_read = False
            instance.read_at = None
            instance.save(update_fields=['is_read', 'read_at', 'updated_at'])
            AuditLog.objects.create(
                action="Inquiry Marked Unread",
                details=f"Inquiry #{instance.id} marked as unread.",
                user=request.user.username,
                ip_address=_get_request_ip(request)
            )
        return Response(InquiryDetailSerializer(instance).data, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'], url_path='archive')
    def archive(self, request, pk=None):
        instance = self.get_object()
        if instance.is_deleted:
            return Response(
                {'detail': 'Restore this inquiry from trash before archiving it.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        instance.status = 'Archived'
        instance.archived_at = timezone.now()
        instance.save(update_fields=['status', 'archived_at', 'updated_at'])
        invalidate_cache(CACHE_KEY_ADMIN_STATS)
        AuditLog.objects.create(
            action="Inquiry Archived",
            details=f"Inquiry #{instance.id} archived.",
            user=request.user.username,
            ip_address=_get_request_ip(request)
        )
        return Response(InquiryDetailSerializer(instance).data, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'], url_path='unarchive')
    def unarchive(self, request, pk=None):
        instance = self.get_object()
        if instance.is_deleted:
            return Response(
                {'detail': 'Restore this inquiry from trash before unarchiving it.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if instance.status == 'Archived':
            instance.status = 'In Review'
        instance.archived_at = None
        instance.save(update_fields=['status', 'archived_at', 'updated_at'])
        invalidate_cache(CACHE_KEY_ADMIN_STATS)
        AuditLog.objects.create(
            action="Inquiry Unarchived",
            details=f"Inquiry #{instance.id} unarchived (status: {instance.status}).",
            user=request.user.username,
            ip_address=_get_request_ip(request)
        )
        return Response(InquiryDetailSerializer(instance).data, status=status.HTTP_200_OK)

    @action(detail=False, methods=['get'], url_path='email-status')
    def email_status(self, request):
        return Response(get_email_integration_status(), status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'], url_path='reply')
    def reply(self, request, pk=None):
        instance = self.get_object()
        if instance.is_deleted:
            return Response(
                {'detail': 'Restore this inquiry from trash before replying.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        email_status = get_email_integration_status()
        if not email_status['configured']:
            return Response(
                {
                    'detail': email_status['reason'],
                    'configured': False,
                    'provider': None,
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        serializer = InquiryReplyInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        subject = serializer.validated_data['subject']
        body = serializer.validated_data['body']

        sent_ok, provider, error_msg = send_inquiry_reply(instance, subject, body)
        reply_record = InquiryReply.objects.create(
            id=f"rep-{uuid.uuid4().hex[:8]}",
            inquiry=instance,
            recipient_email=instance.email,
            subject=subject,
            body=body,
            sent_by=request.user.username,
            provider=provider,
            status='sent' if sent_ok else 'failed',
            error_message=error_msg[:500] if error_msg else '',
        )
        # Mirror into unified inbox-independent CRM outbound email history
        CRMEmailLog.objects.create(
            id=f"eml-{uuid.uuid4().hex[:8]}",
            inquiry=instance,
            recipient_email=instance.email,
            recipient_name=instance.name or '',
            sender_email=email_status.get('sender', ''),
            sent_by_user=request.user,
            sent_by_username=request.user.username,
            subject=subject,
            body_text=body,
            provider=provider or 'none',
            delivery_status=('queued' if provider in ('resend', 'brevo') else 'accepted') if sent_ok else 'failed',
            status_evidence=(
                f"Accepted by {provider}; downstream inbox delivery/bounce requires provider webhooks."
                if sent_ok
                else (error_msg[:255] or 'Provider failed to accept message.')
            ),
            error_message=error_msg[:500] if error_msg else '',
        )

        AuditLog.objects.create(
            action="Inquiry Reply Sent" if sent_ok else "Inquiry Reply Failed",
            details=f"Reply #{reply_record.id} for inquiry #{instance.id} via {provider} ({reply_record.status}).",
            user=request.user.username,
            ip_address=_get_request_ip(request)
        )

        if not sent_ok:
            return Response(
                {
                    'detail': error_msg or 'Email delivery failed.',
                    'reply': InquiryReplySerializer(reply_record).data,
                },
                status=status.HTTP_502_BAD_GATEWAY,
            )

        if instance.status == 'New':
            instance.status = 'Contacted'
            instance.is_read = True
            instance.read_at = instance.read_at or timezone.now()
            instance.save(update_fields=['status', 'is_read', 'read_at', 'updated_at'])
            invalidate_cache(CACHE_KEY_ADMIN_STATS)

        return Response(
            {
                'detail': 'Reply delivered successfully.',
                'reply': InquiryReplySerializer(reply_record).data,
                'inquiry': InquiryDetailSerializer(instance).data,
            },
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=['post'], url_path='convert-to-lead')
    def convert_to_lead(self, request, pk=None):
        """
        Convert an Inquiry into a CRMLead with DB-enforced duplicate prevention.
        Original Inquiry content and history remain completely intact.
        """
        try:
            with transaction.atomic():
                inquiry = (
                    Inquiry.objects.select_for_update()
                    .filter(pk=pk)
                    .first()
                )
                if inquiry is None:
                    return Response({'detail': 'Inquiry not found.'}, status=status.HTTP_404_NOT_FOUND)
                if inquiry.is_deleted:
                    return Response(
                        {'detail': 'Restore this inquiry from trash before converting to a lead.'},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                existing_lead = CRMLead.objects.filter(source_inquiry=inquiry).first()
                if existing_lead is not None:
                    return Response(
                        {
                            'created': False,
                            'duplicate': True,
                            'detail': 'This inquiry has already been converted to a CRM lead.',
                            'lead': CRMLeadSerializer(existing_lead).data,
                            'inquiry': InquiryDetailSerializer(inquiry).data,
                        },
                        status=status.HTTP_200_OK,
                    )

                lead = CRMLead.objects.create(
                    id=f"lead-{uuid.uuid4().hex[:8]}",
                    source_inquiry=inquiry,
                    name=inquiry.name,
                    email=inquiry.email,
                    phone=inquiry.phone,
                    company=inquiry.company,
                    country=inquiry.country,
                    service=inquiry.service,
                    budget=inquiry.budget,
                    project_brief=inquiry.project_brief,
                    source=inquiry.source,
                    stage='New',
                    priority=inquiry.priority,
                    owner=request.user,
                    notes=inquiry.notes,
                    converted_by=request.user.username,
                    converted_at=timezone.now(),
                )
                from .crm_views import record_lead_activity
                record_lead_activity(
                    lead=lead,
                    action='Converted from Inquiry',
                    summary=f"Converted from website inquiry #{inquiry.id} ({inquiry.source}). Original inquiry preserved.",
                    actor=request.user.username,
                    field_name='source_inquiry',
                    old_value='',
                    new_value=inquiry.id,
                )
        except IntegrityError:
            existing_lead = CRMLead.objects.filter(source_inquiry_id=pk).first()
            inquiry = Inquiry.objects.get(pk=pk)
            return Response(
                {
                    'created': False,
                    'duplicate': True,
                    'detail': 'This inquiry has already been converted to a CRM lead.',
                    'lead': CRMLeadSerializer(existing_lead).data if existing_lead else None,
                    'inquiry': InquiryDetailSerializer(inquiry).data,
                },
                status=status.HTTP_200_OK,
            )

        AuditLog.objects.create(
            action="Inquiry Converted to Lead",
            details=f"Inquiry #{inquiry.id} converted to CRM Lead #{lead.id}. Original inquiry preserved.",
            user=request.user.username,
            ip_address=_get_request_ip(request),
        )
        return Response(
            {
                'created': True,
                'duplicate': False,
                'detail': 'Inquiry converted to CRM lead.',
                'lead': CRMLeadSerializer(lead).data,
                'inquiry': InquiryDetailSerializer(inquiry).data,
            },
            status=status.HTTP_201_CREATED,
        )

    @action(detail=False, methods=['get'], url_path='export-csv')
    def export_csv(self, request):
        """Authenticated CSV export with spreadsheet formula injection neutralization."""
        queryset = Inquiry.objects.select_related('crm_lead').filter(is_deleted=False).order_by('-created_at')
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([
            'ID', 'Received Date', 'Name', 'Email', 'Phone', 'Company', 'Country',
            'Service', 'Budget', 'Timeline', 'Status', 'Read', 'Priority',
            'Source', 'Converted Lead ID', 'Project Brief', 'Notes'
        ])
        for inq in queryset:
            lead_id = ''
            try:
                lead_id = inq.crm_lead.id
            except CRMLead.DoesNotExist:
                pass
            writer.writerow([
                _csv_safe(inq.id),
                _csv_safe(inq.created_at.isoformat() if inq.created_at else ''),
                _csv_safe(inq.name),
                _csv_safe(inq.email),
                _csv_safe(inq.phone),
                _csv_safe(inq.company),
                _csv_safe(inq.country),
                _csv_safe(inq.service),
                _csv_safe(inq.budget),
                _csv_safe(inq.timeline),
                _csv_safe(inq.status),
                'Yes' if inq.is_read else 'No',
                _csv_safe(inq.priority),
                _csv_safe(inq.source),
                _csv_safe(lead_id),
                _csv_safe(inq.project_brief),
                _csv_safe(inq.notes),
            ])

        AuditLog.objects.create(
            action="Inquiries CSV Exported",
            details=f"Exported {queryset.count()} inquiries to CSV.",
            user=request.user.username,
            ip_address=_get_request_ip(request),
        )
        response = HttpResponse(buf.getvalue(), content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = 'attachment; filename="BrixelLabs_Inquiries.csv"'
        response['X-Content-Type-Options'] = 'nosniff'
        response['Cache-Control'] = 'private, no-cache, no-store, must-revalidate'
        return response


class ServiceViewSet(viewsets.ModelViewSet):
    """
    API endpoint for BrixelLabs agency service capabilities with automated cache layer.
    """
    queryset = Service.objects.all()
    serializer_class = ServiceSerializer
    permission_classes = [IsAdminOrReadOnly]

    def list(self, request, *args, **kwargs):
        def fetch():
            qs = self.filter_queryset(self.get_queryset())
            return self.get_serializer(qs, many=True).data
        data, was_cached = get_or_set_cached_data(CACHE_KEY_SERVICES, CACHE_TTL_PUBLIC, fetch)
        res = Response(data)
        res['X-Cache'] = 'HIT' if was_cached else 'MISS'
        return res

    def perform_create(self, serializer):
        serializer.save()
        invalidate_cache(CACHE_KEY_SERVICES, CACHE_KEY_ADMIN_STATS)

    def perform_update(self, serializer):
        serializer.save()
        invalidate_cache(CACHE_KEY_SERVICES, CACHE_KEY_ADMIN_STATS)

    def perform_destroy(self, instance):
        instance.delete()
        invalidate_cache(CACHE_KEY_SERVICES, CACHE_KEY_ADMIN_STATS)


class PortfolioItemViewSet(viewsets.ModelViewSet):
    """
    API endpoint for case studies and engineering projects with automated cache layer.
    """
    queryset = PortfolioItem.objects.all()
    serializer_class = PortfolioItemSerializer
    permission_classes = [IsAdminOrReadOnly]

    def list(self, request, *args, **kwargs):
        def fetch():
            qs = self.filter_queryset(self.get_queryset())
            return self.get_serializer(qs, many=True).data
        data, was_cached = get_or_set_cached_data(CACHE_KEY_PORTFOLIO, CACHE_TTL_PUBLIC, fetch)
        res = Response(data)
        res['X-Cache'] = 'HIT' if was_cached else 'MISS'
        return res

    def perform_create(self, serializer):
        serializer.save()
        invalidate_cache(CACHE_KEY_PORTFOLIO, CACHE_KEY_ADMIN_STATS)

    def perform_update(self, serializer):
        serializer.save()
        invalidate_cache(CACHE_KEY_PORTFOLIO, CACHE_KEY_ADMIN_STATS)

    def perform_destroy(self, instance):
        instance.delete()
        invalidate_cache(CACHE_KEY_PORTFOLIO, CACHE_KEY_ADMIN_STATS)


class TeamMemberViewSet(viewsets.ModelViewSet):
    """
    API endpoint for leadership and engineering team members with automated cache layer.
    """
    queryset = TeamMember.objects.all()
    serializer_class = TeamMemberSerializer
    permission_classes = [IsAdminOrReadOnly]

    def list(self, request, *args, **kwargs):
        def fetch():
            qs = self.filter_queryset(self.get_queryset())
            return self.get_serializer(qs, many=True).data
        data, was_cached = get_or_set_cached_data(CACHE_KEY_TEAM, CACHE_TTL_PUBLIC, fetch)
        res = Response(data)
        res['X-Cache'] = 'HIT' if was_cached else 'MISS'
        return res

    def perform_create(self, serializer):
        serializer.save()
        invalidate_cache(CACHE_KEY_TEAM, CACHE_KEY_ADMIN_STATS)

    def perform_update(self, serializer):
        serializer.save()
        invalidate_cache(CACHE_KEY_TEAM, CACHE_KEY_ADMIN_STATS)

    def perform_destroy(self, instance):
        instance.delete()
        invalidate_cache(CACHE_KEY_TEAM, CACHE_KEY_ADMIN_STATS)


INTERNAL_SETTING_KEYS = {
    'crm_config',
    'crm_notification_prefs',
    'outreach_settings',
    'outreach_email_accounts',
    'outreach_ai_config',
}


def _is_internal_setting_key(key):
    k = str(key or '').strip().lower()
    return k in INTERNAL_SETTING_KEYS or k.startswith(('crm_', 'outreach_'))


class SiteSettingViewSet(viewsets.ModelViewSet):
    """
    API endpoint for public company metadata and configurations with automated cache layer.
    Internal CRM/Outreach configuration keys are NEVER exposed to non-admin callers.
    Mutations require CRM Admin role.
    """
    queryset = SiteSetting.objects.all()
    serializer_class = SiteSettingSerializer
    permission_classes = [IsAdminOrReadOnly]

    def list(self, request, *args, **kwargs):
        def fetch():
            qs = self.filter_queryset(self.get_queryset())
            return self.get_serializer(qs, many=True).data
        data, was_cached = get_or_set_cached_data(CACHE_KEY_SETTINGS, CACHE_TTL_PUBLIC, fetch)
        if resolve_crm_role(request.user) != 'admin':
            data = [row for row in data if not _is_internal_setting_key(row.get('key'))]
        res = Response(data)
        res['X-Cache'] = 'HIT' if was_cached else 'MISS'
        return res

    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        if _is_internal_setting_key(instance.key) and resolve_crm_role(request.user) != 'admin':
            return Response({'detail': 'You do not have permission to access this internal setting.'}, status=status.HTTP_403_FORBIDDEN)
        return super().retrieve(request, *args, **kwargs)

    def perform_create(self, serializer):
        serializer.save()
        invalidate_cache(CACHE_KEY_SETTINGS)

    def perform_update(self, serializer):
        serializer.save()
        invalidate_cache(CACHE_KEY_SETTINGS)

    def perform_destroy(self, instance):
        instance.delete()
        invalidate_cache(CACHE_KEY_SETTINGS)


class AuditLogViewSet(viewsets.ReadOnlyModelViewSet):
    """
    API endpoint for audit history logs.
    Strictly restricted to CRM Admin role with secret/PII redaction matching /api/crm/audit-logs/.
    """
    queryset = AuditLog.objects.all()
    serializer_class = AuditLogSerializer
    permission_classes = [IsCRMAdminUser]

    def _redact_item(self, item):
        from .crm_settings_audit_views import redact_sensitive_text
        if isinstance(item, dict) and 'details' in item:
            item = dict(item)
            item['details'] = redact_sensitive_text(item['details'])
        return item

    def list(self, request, *args, **kwargs):
        resp = super().list(request, *args, **kwargs)
        if isinstance(resp.data, list):
            resp.data = [self._redact_item(r) for r in resp.data]
        elif isinstance(resp.data, dict) and isinstance(resp.data.get('results'), list):
            resp.data = {**resp.data, 'results': [self._redact_item(r) for r in resp.data['results']]}
        return resp

    def retrieve(self, request, *args, **kwargs):
        resp = super().retrieve(request, *args, **kwargs)
        resp.data = self._redact_item(resp.data)
        return resp


class NewsletterSubscriberViewSet(viewsets.ModelViewSet):
    """
    API endpoint for Newsletter subscriptions.
    Public can subscribe (POST); Admin/Sales can read; Admin only can edit/delete.
    """
    queryset = NewsletterSubscriber.objects.all()
    serializer_class = NewsletterSubscriberSerializer
    permission_classes = [NewsletterPermission]
    throttle_scope = 'newsletter'

    def get_permissions(self):
        return [NewsletterPermission()]

    def perform_create(self, serializer):
        subscriber = serializer.save()
        AuditLog.objects.create(
            action="New Newsletter Subscriber",
            details=f"Email '{subscriber.email}' subscribed to Engineering Insights newsletter.",
            user="Public Subscriber",
            ip_address=self.request.META.get('REMOTE_ADDR')
        )
        send_newsletter_welcome_async(subscriber)


class AdminDashboardStatsView(APIView):
    """
    Aggregates real-time business and system statistics for the Admin Command Center.
    Cached for 120 seconds to prevent repetitive aggregation pressure under load.
    Requires verified staff credentials.
    """
    permission_classes = [IsStrictStaffUser]

    def get(self, request):
        def compute_stats():
            active_inquiries = Inquiry.objects.filter(is_deleted=False)
            total_inquiries = active_inquiries.count()
            new_inquiries = active_inquiries.filter(status='New').count()
            in_review = active_inquiries.filter(status='In Review').count()
            closed_won = active_inquiries.filter(status='Closed / Won').count()
            urgent_inquiries = active_inquiries.filter(priority='Urgent').count()
            
            conversion_rate = round((closed_won / total_inquiries * 100), 1) if total_inquiries > 0 else 0.0

            services_count = Service.objects.filter(active=True).count()
            portfolio_count = PortfolioItem.objects.count()
            team_count = TeamMember.objects.filter(status='Active').count()

            recent_inquiries = InquirySerializer(active_inquiries[:5], many=True).data
            recent_audit_logs = AuditLogSerializer(AuditLog.objects.all()[:6], many=True).data

            return {
                'kpis': {
                    'totalInquiries': total_inquiries,
                    'newInquiries': new_inquiries,
                    'inReview': in_review,
                    'closedWon': closed_won,
                    'urgentInquiries': urgent_inquiries,
                    'conversionRate': f"{conversion_rate}%",
                    'activeServices': services_count,
                    'portfolioProjects': portfolio_count,
                    'teamMembers': team_count,
                },
                'recentInquiries': recent_inquiries,
                'recentAuditLogs': recent_audit_logs,
                'serverTime': timezone.now().isoformat()
            }

        data, was_cached = get_or_set_cached_data(CACHE_KEY_ADMIN_STATS, CACHE_TTL_STATS, compute_stats)
        role = resolve_crm_role(request.user)
        can_view_inquiries = role in ('admin', 'sales', 'viewer')
        can_view_audit = role == 'admin'

        kpis = dict(data['kpis'])
        if not can_view_inquiries:
            for key in ('totalInquiries', 'newInquiries', 'inReview', 'closedWon', 'urgentInquiries', 'conversionRate'):
                kpis[key] = None

        projected = {
            'kpis': kpis,
            'recentInquiries': data['recentInquiries'] if can_view_inquiries else [],
            'recentAuditLogs': data['recentAuditLogs'] if can_view_audit else [],
            'serverTime': data['serverTime'],
        }
        res = Response(projected)
        res['X-Cache'] = 'HIT' if was_cached else 'MISS'
        return res


class CacheMetricsView(APIView):
    """Diagnostic endpoint to inspect live cache hit/miss ratio (CRM Admin only)."""
    permission_classes = [IsCRMAdminUser]

    def get(self, request):
        return Response(get_cache_metrics())

    def delete(self, request):
        reset_cache_metrics()
        return Response({'status': 'Cache metrics reset to zero.'})


class CustomAuthLoginView(APIView):
    """
    Authenticates admin user credentials and returns JWT Bearer tokens + profile payload.
    """
    permission_classes = [permissions.AllowAny]
    throttle_scope = 'auth_login'

    def post(self, request):
        username = str(request.data.get('username') or request.data.get('email') or '').strip()
        password = str(request.data.get('password') or '')

        if not username or not password:
            return Response(
                {'detail': 'Username/email and password are required.'}, 
                status=status.HTTP_400_BAD_REQUEST
            )

        # Enforce reasonable input bounds to prevent CPU exhaustion on password hashing
        if len(username) > 254 or len(password) > 4096:
            return Response(
                {'detail': 'Invalid username/email or password length.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        user = authenticate(request, username=username, password=password)
        
        # If username was passed as email, try looking up user by email
        if user is None and '@' in username:
            from django.contrib.auth.models import User
            try:
                user_obj = User.objects.get(email=username)
                user = authenticate(request, username=user_obj.username, password=password)
            except (User.DoesNotExist, User.MultipleObjectsReturned):
                user = None

        if user is not None and user.is_active:
            # Server-side authorization check: user must be staff/superuser
            if not (user.is_staff or user.is_superuser):
                AuditLog.objects.create(
                    action="Non-Staff Login Rejected",
                    details=f"Valid credentials provided for non-staff account '{user.username}', access denied.",
                    user=user.username,
                    ip_address=request.META.get('REMOTE_ADDR')
                )
                return Response(
                    {'detail': 'Invalid username/email or password.'}, 
                    status=status.HTTP_401_UNAUTHORIZED
                )

            # Check if Two-Factor Authentication (2FA) is enabled for this admin
            has_2fa = hasattr(user, 'two_factor') and user.two_factor.is_enabled
            if has_2fa:
                # Issue short-lived (5 min) temporary token exclusively for the 2FA verification step
                from datetime import timedelta
                temp_token = RefreshToken.for_user(user)
                temp_access = temp_token.access_token
                temp_access['2fa_pending'] = True
                temp_access.set_exp(lifetime=timedelta(minutes=5))
                return Response({
                    'requires_2fa': True,
                    'temp_token': str(temp_access),
                    'user': {
                        'id': user.id,
                        'username': user.username,
                        'email': user.email
                    }
                })

            refresh = RefreshToken.for_user(user)
            
            # Log login action
            AuditLog.objects.create(
                action="Admin Authenticated",
                details=f"User '{user.username}' successfully logged into the Command Center.",
                user=user.username,
                ip_address=request.META.get('REMOTE_ADDR')
            )

            return Response({
                'access': str(refresh.access_token),
                'refresh': str(refresh),
                'user': {
                    'id': user.id,
                    'username': user.username,
                    'email': user.email,
                    'is_staff': user.is_staff,
                    'is_superuser': user.is_superuser,
                }
            })
        else:
            return Response(
                {'detail': 'Invalid username/email or password.'}, 
                status=status.HTTP_401_UNAUTHORIZED
            )


class HealthCheckView(APIView):
    """
    Public health check endpoint.
    """
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        return Response({
            'status': 'healthy',
            'engine': 'Django 5.2 + DRF',
            'system': 'BrixelLabs AI Engineering Platform Backend',
            'timestamp': timezone.now().isoformat()
        })


# ==============================================================================
# Crash Reporting Endpoint (Day One Observability)
# ==============================================================================
class CrashReportViewSet(viewsets.ModelViewSet):
    """
    Ingests frontend/client runtime exceptions and unhandled crashes.
    Public clients can report incidents (POST).
    Reviewing crash incident history is restricted to authenticated engineering admins.
    """
    queryset = CrashReport.objects.all()
    serializer_class = CrashReportSerializer
    throttle_scope = 'crash_report'

    def get_permissions(self):
        if self.action == 'create':
            return [permissions.AllowAny()]
        return [IsStrictStaffUser()]

    def perform_create(self, serializer):
        import uuid
        incident_id = f"inc-{uuid.uuid4().hex[:8]}"
        ip_addr = self.request.META.get('HTTP_X_FORWARDED_FOR', '').split(',')[0].strip() or self.request.META.get('REMOTE_ADDR')
        user_agent = self.request.META.get('HTTP_USER_AGENT', '')
        
        crash = serializer.save(
            incident_id=incident_id,
            ip_address=ip_addr,
            user_agent=user_agent[:500] if user_agent else ''
        )

        # Log critical incidents into immutable AuditLog
        if crash.severity == 'critical':
            AuditLog.objects.create(
                action="Critical Crash Reported",
                details=f"Incident #{crash.incident_id}: {crash.error_message[:120]} on URL: {crash.url}",
                user="CrashTelemetry",
                ip_address=ip_addr
            )


# ==============================================================================
# Remote App Version & Force Update Management Endpoint
# ==============================================================================
class AppVersionView(APIView):
    """
    Returns platform version integrity and force-update status.
    Used by client apps and web SPAs to enforce updates when breaking or
    security patches are released.
    """
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        raw_platform = request.query_params.get('platform', 'web')
        # Sanitize and strictly allowlist platform identifier
        import re
        clean_platform = re.sub(r'[^a-zA-Z0-9_-]', '', str(raw_platform)).lower()[:32]
        if clean_platform not in ('web', 'android', 'ios'):
            clean_platform = 'web'
        
        try:
            version_config = AppVersion.objects.get(platform=clean_platform)
            return Response(AppVersionSerializer(version_config).data)
        except AppVersion.DoesNotExist:
            # Fallback default configuration
            return Response({
                'platform': clean_platform,
                'current_version': '2.4.0',
                'min_supported_version': '2.0.0',
                'force_update': False,
                'update_title': 'Update Available',
                'update_message': 'A new performance and security update is available for BrixelLabs.',
                'release_notes': [
                    'Enterprise security enhancements',
                    'Database constraints and audit immutability',
                    'Day-one crash telemetry and force update support'
                ],
                'download_url': '/',
                'updated_at': timezone.now().isoformat()
            })


# ==============================================================================
# Admin Two-Factor Authentication (2FA / TOTP) Endpoints
# ==============================================================================
class TwoFactorVerifyView(APIView):
    """
    Validates a 6-digit TOTP code or 8-digit emergency backup recovery code
    against the temporary pre-auth JWT token.
    """
    permission_classes = [permissions.AllowAny]
    throttle_scope = 'auth_login'

    def post(self, request):
        from rest_framework_simplejwt.tokens import AccessToken
        from django.contrib.auth.models import User

        temp_token_str = request.data.get('temp_token')
        code = str(request.data.get('code') or '').strip()

        if not temp_token_str or not code:
            return Response(
                {'detail': 'Temporary auth token and 2FA code are required.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            token = AccessToken(temp_token_str)
            if token.get('2fa_pending') is not True:
                return Response(
                    {'detail': 'Invalid or expired 2FA verification session. Please log in again.'},
                    status=status.HTTP_401_UNAUTHORIZED
                )
            user_id = token['user_id']
            user = User.objects.get(id=user_id)
        except Exception:
            return Response(
                {'detail': 'Invalid or expired 2FA verification session. Please log in again.'},
                status=status.HTTP_401_UNAUTHORIZED
            )

        if not user.is_active or not (user.is_staff or user.is_superuser):
            return Response(
                {'detail': 'Invalid or expired 2FA verification session. Please log in again.'},
                status=status.HTTP_401_UNAUTHORIZED
            )

        if not hasattr(user, 'two_factor') or not user.two_factor.is_enabled:
            return Response(
                {'detail': 'Two-factor authentication is not active on this account.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        two_factor = user.two_factor
        is_valid = False
        used_backup_code = False

        # 1. Check standard 6-digit TOTP
        if len(code.replace(' ', '')) == 6 and code.replace(' ', '').isdigit():
            is_valid = verify_totp_code(two_factor.secret_key, code)

        # 2. Check 8-digit emergency backup recovery code
        if not is_valid:
            formatted_code = code.strip()
            if len(formatted_code) == 8 and formatted_code.isdigit():
                formatted_code = f"{formatted_code[:4]}-{formatted_code[4:]}"
            
            code_hash = hashlib.sha256(formatted_code.encode('utf-8')).hexdigest()
            if code_hash in two_factor.backup_codes:
                is_valid = True
                used_backup_code = True
                # Consume single-use backup code
                two_factor.backup_codes.remove(code_hash)
                two_factor.save(update_fields=['backup_codes'])

        if not is_valid:
            AuditLog.objects.create(
                action="2FA Verification Failed",
                details=f"Invalid 2FA code entered for user '{user.username}'.",
                user=user.username,
                ip_address=request.META.get('REMOTE_ADDR')
            )
            return Response(
                {'detail': 'Invalid authenticator code. Please check your app or enter a backup code.'},
                status=status.HTTP_401_UNAUTHORIZED
            )

        # 2FA succeeded: issue permanent access and refresh tokens
        refresh = RefreshToken.for_user(user)
        AuditLog.objects.create(
            action="Admin 2FA Succeeded",
            details=f"User '{user.username}' successfully completed 2FA challenge {'via backup code' if used_backup_code else 'via TOTP'}.",
            user=user.username,
            ip_address=request.META.get('REMOTE_ADDR')
        )

        return Response({
            'access': str(refresh.access_token),
            'refresh': str(refresh),
            'user': {
                'id': user.id,
                'username': user.username,
                'email': user.email,
                'is_staff': user.is_staff,
                'is_superuser': user.is_superuser,
            }
        })


class TwoFactorSetupView(APIView):
    """
    Initiates 2FA setup for authenticated staff.
    Generates new secret and otpauth URI.
    """
    permission_classes = [IsStrictStaffUser]

    def post(self, request):
        user = request.user
        secret = generate_base32_secret()

        # Update or create Admin2FA record (not enabled until verified!)
        two_factor, _ = Admin2FA.objects.get_or_create(user=user)
        two_factor.secret_key = secret
        two_factor.is_enabled = False
        two_factor.save()

        otpauth_uri = format_otpauth_uri(secret, user.email or user.username)

        return Response({
            'secret': secret,
            'otpauth_uri': otpauth_uri,
            'username': user.username,
            'instructions': 'Enter this secret key in Google Authenticator, 1Password, or Authy, then submit the 6-digit code to confirm.'
        })


class TwoFactorConfirmView(APIView):
    """
    Confirms 2FA setup by validating the first live 6-digit TOTP code.
    Generates single-use emergency backup recovery codes.
    """
    permission_classes = [IsStrictStaffUser]

    def post(self, request):
        user = request.user
        code = request.data.get('code', '').strip()

        if not hasattr(user, 'two_factor'):
            return Response(
                {'detail': 'Please initiate 2FA setup first.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        two_factor = user.two_factor
        if not verify_totp_code(two_factor.secret_key, code):
            return Response(
                {'detail': 'Invalid code. Please ensure your device clock is synchronized.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Generate single-use recovery backup codes
        plaintext_codes, hashed_codes = generate_backup_codes(count=6)
        two_factor.is_enabled = True
        two_factor.backup_codes = hashed_codes
        two_factor.save()

        AuditLog.objects.create(
            action="2FA Activated",
            details=f"Two-factor authentication successfully enabled on account '{user.username}'.",
            user=user.username,
            ip_address=request.META.get('REMOTE_ADDR')
        )

        return Response({
            'success': True,
            'message': 'Two-factor authentication successfully activated.',
            'backup_codes': plaintext_codes,
            'warning': 'Store these backup recovery codes in a secure password vault. Each code can only be used once.'
        })


class CacheMetricsView(APIView):
    """
    Diagnostic telemetry endpoint reporting live cache hits, misses, hit ratio, and engine status.
    Strictly CRM Admin only.
    """
    permission_classes = [IsCRMAdminUser]

    def get(self, request):
        from .cache_utils import get_cache_metrics
        from django.conf import settings
        cache_backend = settings.CACHES['default']['BACKEND'].split('.')[-1]
        metrics = get_cache_metrics()
        return Response({
            'status': 'active',
            'cache_engine': cache_backend,
            'metrics': metrics
        })


class DataDeletionRequestView(APIView):
    """
    GDPR (Article 17) & CCPA compliant self-service data erasure endpoint.
    Permanently erases subscriber records, anonymizes client inquiries and Outreach prospects,
    and records a minimal gdpr_erasure suppression entry to prevent future re-contact.
    """
    permission_classes = [permissions.AllowAny]
    throttle_scope = 'privacy_request'

    def post(self, request):
        import re
        raw_email = str(request.data.get('email') or '').strip().lower()
        if not raw_email or len(raw_email) > 254 or not re.match(r'^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$', raw_email):
            return Response(
                {'detail': 'A valid email address (max 254 characters) is required to process the data erasure request.'},
                status=status.HTTP_400_BAD_REQUEST
            )
        email = raw_email
        reason = str(request.data.get('reason') or 'User requested GDPR/CCPA erasure')[:500]
        
        # 1. Remove from newsletter subscribers
        deleted_subs, _ = NewsletterSubscriber.objects.filter(email__iexact=email).delete()
        
        # 2. Anonymize past inquiries
        matching_inquiries = Inquiry.objects.filter(email__iexact=email)
        inquiries_count = matching_inquiries.count()
        matching_inquiries.update(
            name='[Redacted per GDPR Erasure Request]',
            phone='',
            company='[Redacted]',
            project_brief='[Anonymized and wiped pursuant to GDPR Art. 17 / CCPA user request]'
        )
        
        # 2b. Anonymize matching Outreach prospects and add persistent gdpr_erasure suppression
        from .models import OutreachProspect, OutreachSuppression
        matching_prospects = OutreachProspect.objects.filter(email_normalized=email)
        prospects_count = matching_prospects.count()
        matching_prospects.update(
            first_name='',
            last_name='',
            full_name='[Redacted per GDPR Erasure Request]',
            role_title='',
            phone='',
            linkedin_url='',
            notes='',
            stage='Unsubscribed',
            delivery_blocked=True,
            delivery_blocked_reason='GDPR/CCPA erasure request',
            is_archived=True,
        )
        OutreachSuppression.objects.update_or_create(
            email_normalized=email,
            defaults={
                'reason': 'gdpr_erasure',
                'source': 'Self-Service Privacy Portal',
                'is_active': True,
                'notes': 'Retained minimally to prevent future outreach contact.',
            },
        )

        import uuid
        reference_id = f"DEL-{uuid.uuid4().hex[:8].upper()}"
        
        # 3. Create persistent compliance audit log
        AuditLog.objects.create(
            action="GDPR Data Erasure Request Executed",
            details=f"Processed deletion for email '{email}' (Ref: {reference_id}). Removed {deleted_subs} subscriptions, anonymized {inquiries_count} inquiry and {prospects_count} outreach prospect records, and added suppression.",
            user="Self-Service Privacy Portal",
            ip_address=request.META.get('REMOTE_ADDR')
        )
        
        return Response({
            'success': True,
            'reference_id': reference_id,
            'message': 'Your personal data erasure request has been processed in accordance with GDPR Article 17 and CCPA.',
            'timestamp': timezone.now().isoformat()
        }, status=status.HTTP_200_OK)


class UnsubscribeView(APIView):
    """
    CAN-SPAM & GDPR compliant one-click email unsubscribe handler.
    """
    permission_classes = [permissions.AllowAny]
    throttle_scope = 'privacy_request'

    def post(self, request):
        import re
        raw_email = str(request.data.get('email') or '').strip().lower()
        if not raw_email or len(raw_email) > 254 or not re.match(r'^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$', raw_email):
            return Response(
                {'detail': 'A valid email address (max 254 characters) is required.'},
                status=status.HTTP_400_BAD_REQUEST
            )
        email = raw_email
        
        deleted, _ = NewsletterSubscriber.objects.filter(email__iexact=email).delete()

        # Persist suppression record so unsubscribed recipients can never receive future Outreach
        try:
            from .models import OutreachSuppression, OutreachProspect
            OutreachSuppression.objects.update_or_create(
                email_normalized=email,
                defaults={
                    'reason': 'unsubscribed',
                    'source': 'One-Click Unsubscribe',
                    'is_active': True,
                    'created_by': 'Email Preference Center',
                },
            )
            OutreachProspect.objects.filter(email_normalized=email).exclude(stage='Converted').update(stage='Unsubscribed')
        except Exception as exc:
            logger.warning(f"Outreach suppression persistence skipped: {type(exc).__name__}")

        AuditLog.objects.create(
            action="Email Unsubscribed",
            details=f"User '{email}' opted out of email updates.",
            user="Email Preference Center",
            ip_address=request.META.get('REMOTE_ADDR')
        )
        
        return Response({
            'success': True,
            'message': f"You have been successfully unsubscribed from all BrixelLabs engineering updates and newsletters. No further automated communications will be sent to {email}."
        })




