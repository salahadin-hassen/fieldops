from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.core.tenancy import MANAGERS, OrgScopedMixin

from . import services
from .models import Notification, NotificationStatus


class NotificationSerializer(serializers.ModelSerializer):
    kind_display = serializers.CharField(source="get_kind_display", read_only=True)

    class Meta:
        model = Notification
        fields = [
            "id",
            "kind",
            "kind_display",
            "recipient_email",
            "subject",
            "status",
            "attempts",
            "last_error",
            "next_attempt_at",
            "sent_at",
            "target_type",
            "target_id",
            "created_at",
        ]


@extend_schema(parameters=[OpenApiParameter("status", str)])
class NotificationViewSet(OrgScopedMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    """Delivery log for the organization's outgoing notifications, with manual retry of failures."""

    queryset = Notification.objects.none()
    serializer_class = NotificationSerializer
    required_roles = {"*": MANAGERS}

    def get_queryset(self):
        qs = Notification.objects.filter(organization=self.organization)
        wanted = self.request.query_params.get("status")
        if wanted in NotificationStatus.values:
            qs = qs.filter(status=wanted)
        return qs

    @extend_schema(request=None, responses=NotificationSerializer)
    @action(detail=True, methods=["post"])
    def retry(self, request, org_slug, pk):
        return Response(NotificationSerializer(services.retry(self.membership, self.get_object())).data)
