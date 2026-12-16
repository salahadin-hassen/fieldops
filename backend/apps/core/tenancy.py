"""Tenant resolution and role checks (ADR-0003).

Every tenant endpoint is mounted under /api/v1/orgs/<org_slug>/ and uses OrgScopedMixin, which
resolves the caller's *active* membership for that slug. Absent membership is a 404 so the
existence of other organizations is not revealed. Role requirements are declared per action.
"""

from django.http import Http404
from rest_framework import permissions, serializers

from apps.identity.models import Membership, Role

MANAGERS = frozenset({Role.OWNER, Role.MANAGER})
EVERYONE = frozenset({Role.OWNER, Role.MANAGER, Role.TECHNICIAN})
OWNERS = frozenset({Role.OWNER})


class HasOrgRole(permissions.BasePermission):
    """Checks view.required_roles[action] (or ['*']) against the resolved membership."""

    def has_permission(self, request, view) -> bool:
        membership = getattr(request, "membership", None)
        if membership is None:
            return False
        required = view.get_required_roles()
        return membership.role in required


class OrgScopedMixin:
    """Resolve request.membership from the URL and scope everything to its organization."""

    permission_classes = [permissions.IsAuthenticated, HasOrgRole]
    required_roles: dict[str, frozenset] = {"*": MANAGERS}

    def perform_authentication(self, request):
        # DRF's initial() runs authentication, then permissions, then throttles. Resolving the
        # membership here guarantees it exists before any permission check reads it.
        super().perform_authentication(request)
        request.membership = None
        if request.user and request.user.is_authenticated:
            membership = (
                Membership.objects.select_related("organization", "user")
                .filter(user=request.user, organization__slug=self.kwargs.get("org_slug"), is_active=True)
                .first()
            )
            if membership is None:
                raise Http404
            request.membership = membership
            # Mirror onto the Django request so the access log can record the org id.
            request._request.membership = membership

    def get_required_roles(self) -> frozenset:
        action = getattr(self, "action", None) or self.request.method.lower()
        return self.required_roles.get(action, self.required_roles.get("*", MANAGERS))

    @property
    def membership(self) -> Membership:
        return self.request.membership

    @property
    def organization(self):
        return self.request.membership.organization

    def get_serializer_context(self):
        context = super().get_serializer_context()
        if getattr(self.request, "membership", None) is not None:
            context["membership"] = self.request.membership
        return context


class OrgScopedRelatedField(serializers.PrimaryKeyRelatedField):
    """A PK field whose queryset is restricted to the requesting organization.

    A UUID belonging to another tenant is indistinguishable from a non-existent one.
    """

    def __init__(self, *, model, extra_filter: dict | None = None, **kwargs):
        self.model = model
        self.extra_filter = extra_filter or {}
        super().__init__(queryset=model.objects.none(), **kwargs)

    def get_queryset(self):
        membership = self.context.get("membership")
        if membership is None:
            return self.model.objects.none()
        return self.model.objects.filter(organization=membership.organization, **self.extra_filter)
