from rest_framework import permissions

class IsAdminOrReadOnly(permissions.BasePermission):
    """
    Allow GET / read-only access for all public users,
    STRICTLY require CRM Admin credentials for any state mutation (POST, PUT, PATCH, DELETE).
    Never trust browser claims, non-staff users, or lower CRM roles (Sales/Delivery/Viewer).
    """
    def has_permission(self, request, view):
        if request.method in permissions.SAFE_METHODS:
            return True
        from .crm_permissions import resolve_crm_role
        return resolve_crm_role(request.user) == 'admin'


class IsCRMAdminUser(permissions.BasePermission):
    """Requires an authenticated, active CRM Admin / superuser (or legacy ungrouped staff)."""
    def has_permission(self, request, view):
        from .crm_permissions import resolve_crm_role
        return resolve_crm_role(request.user) == 'admin'


class NewsletterPermission(permissions.BasePermission):
    """
    Public visitors may subscribe (POST).
    Reading subscriber PII requires CRM Admin or Sales.
    Updating/deleting subscribers requires CRM Admin only.
    """
    def has_permission(self, request, view):
        action = getattr(view, 'action', None)
        if request.method == 'POST' and action in ('create', None):
            return True
        from .crm_permissions import resolve_crm_role
        role = resolve_crm_role(request.user)
        if role is None:
            return False
        if request.method in permissions.SAFE_METHODS:
            return role in ('admin', 'sales')
        return role == 'admin'


class InquiryPermission(permissions.BasePermission):
    """
    Allow public visitors to submit an inquiry (POST).
    Enforce CRM RBAC on reading and managing inquiries:
    - Read (GET/HEAD/OPTIONS): admin, sales, viewer (legacy staff defaults to admin).
    - Triage/Write (PATCH/PUT/actions): admin, sales.
    - Delete/Restore: admin only.
    Delivery role, non-staff users, and anonymous callers are denied on protected methods.
    """
    def has_permission(self, request, view):
        action = getattr(view, 'action', None)
        if request.method == 'POST' and action == 'create':
            return True
        if request.method == 'POST' and action is None:
            return True

        from .crm_permissions import resolve_crm_role, user_can_access_section
        role = resolve_crm_role(request.user)
        if role is None:
            return False

        if action in ('destroy', 'restore') or request.method == 'DELETE':
            return role == 'admin'

        if action == 'export_csv':
            return role in ('admin', 'sales')

        if request.method in permissions.SAFE_METHODS:
            return user_can_access_section(request.user, 'leads', write=False)

        return user_can_access_section(request.user, 'leads', write=True)


class IsStrictStaffUser(permissions.BasePermission):
    """
    Strict permission requiring authenticated staff/admin credentials.
    Rejects any unauthenticated or non-staff user tokens.
    """
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.is_staff)

