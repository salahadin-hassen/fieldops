from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins, viewsets

from apps.core.params import uuid_param
from apps.core.tenancy import MANAGERS, OrgScopedMixin

from .models import AuditEvent
from .serializers import AuditEventSerializer


@extend_schema(
    parameters=[
        OpenApiParameter("target_type", str),
        OpenApiParameter("target_id", str),
        OpenApiParameter("action", str),
    ]
)
class AuditEventViewSet(OrgScopedMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    """Read-only by construction: there is no create, update or delete route."""

    queryset = AuditEvent.objects.none()
    serializer_class = AuditEventSerializer
    required_roles = {"*": MANAGERS}

    def get_queryset(self):
        qs = AuditEvent.objects.filter(organization=self.organization)
        params = self.request.query_params
        if params.get("target_type"):
            qs = qs.filter(target_type=params["target_type"])
        target_id = uuid_param(params, "target_id")
        if target_id:
            qs = qs.filter(target_id=target_id)
        if params.get("action"):
            qs = qs.filter(action__startswith=params["action"])
        return qs
