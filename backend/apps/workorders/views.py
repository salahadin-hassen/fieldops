from datetime import datetime, time, timedelta

from django.db.models import Prefetch
from django.utils import timezone
from django.utils.dateparse import parse_date
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.params import uuid_param
from apps.core.tenancy import EVERYONE, MANAGERS, OrgScopedMixin
from apps.identity.models import Membership, Role
from apps.servicedesk.models import Estimate, EstimateStatus, RequestStatus, ServiceRequest

from . import services
from .models import LaborEntry, MaterialEntry, TimeOff, WorkNote, WorkOrder, WorkOrderStatus, WorkOrderTransition
from .serializers import (
    ActionInputSerializer,
    AssignInputSerializer,
    LaborEntrySerializer,
    MaterialEntrySerializer,
    ScheduleInputSerializer,
    TimeOffSerializer,
    WorkNoteSerializer,
    WorkOrderDetailSerializer,
    WorkOrderListSerializer,
)


def _date_param(params, name):
    value = params.get(name)
    if not value:
        return None
    parsed = parse_date(value)
    if parsed is None:
        raise ValidationError({name: ["Use YYYY-MM-DD."]})
    return parsed


@extend_schema(
    parameters=[
        OpenApiParameter("status", str, description="A status, or 'open' for all not completed/closed/cancelled."),
        OpenApiParameter("technician", str),
        OpenApiParameter("customer", str),
        OpenApiParameter("service_request", str),
        OpenApiParameter("scheduled_from", str, description="YYYY-MM-DD (UTC)"),
        OpenApiParameter("scheduled_to", str, description="YYYY-MM-DD (UTC), inclusive"),
        OpenApiParameter("unassigned", bool),
    ]
)
class WorkOrderViewSet(OrgScopedMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """Technicians see only work orders currently assigned to them: other jobs are a 404."""

    queryset = WorkOrder.objects.none()

    required_roles = {
        "list": EVERYONE,
        "retrieve": EVERYONE,
        "labor": EVERYONE,
        "materials": EVERYONE,
        "notes": EVERYONE,
        "start": EVERYONE,
        "pause": EVERYONE,
        "resume": EVERYONE,
        "submit": EVERYONE,
        "*": MANAGERS,
    }

    def get_serializer_class(self):
        return WorkOrderListSerializer if self.action == "list" else WorkOrderDetailSerializer

    def get_queryset(self):
        qs = WorkOrder.objects.filter(organization=self.organization).select_related(
            "service_request__customer", "service_request__location", "assigned_technician__user", "estimate"
        )
        if self.membership.role == Role.TECHNICIAN:
            qs = qs.filter(assigned_technician=self.membership)
        if self.action != "list":
            return qs.prefetch_related(
                Prefetch("labor_entries", LaborEntry.objects.select_related("technician__user")),
                Prefetch("material_entries", MaterialEntry.objects.select_related("recorded_by__user")),
                Prefetch("notes", WorkNote.objects.select_related("author__user")),
                Prefetch("transitions", WorkOrderTransition.objects.select_related("actor__user")),
            )
        params = self.request.query_params
        status_filter = params.get("status")
        if status_filter == "open":
            qs = qs.exclude(status__in=[WorkOrderStatus.COMPLETED, WorkOrderStatus.CLOSED, WorkOrderStatus.CANCELLED])
        elif status_filter:
            wanted = [s for s in status_filter.split(",") if s in WorkOrderStatus.values]
            qs = qs.filter(status__in=wanted)
        for param, field in (
            ("technician", "assigned_technician_id"),
            ("customer", "service_request__customer_id"),
            ("service_request", "service_request_id"),
        ):
            value = uuid_param(params, param)
            if value:
                qs = qs.filter(**{field: value})
        if params.get("unassigned") == "true":
            qs = qs.filter(assigned_technician__isnull=True)
        tz = timezone.get_current_timezone()
        start = _date_param(params, "scheduled_from")
        if start:
            qs = qs.filter(scheduled_end__gt=datetime.combine(start, time.min, tz))
        end = _date_param(params, "scheduled_to")
        if end:
            qs = qs.filter(scheduled_start__lte=datetime.combine(end, time.max, tz))
        return qs

    def _respond(self, work_order, code=status.HTTP_200_OK):
        fresh = self.get_queryset().get(pk=work_order.pk)
        return Response(WorkOrderDetailSerializer(fresh, context=self.get_serializer_context()).data, status=code)

    @extend_schema(request=ScheduleInputSerializer, responses=WorkOrderDetailSerializer)
    @action(detail=True, methods=["post"])
    def schedule(self, request, org_slug, pk):
        serializer = ScheduleInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        work_order = services.schedule(
            self.membership,
            self.get_object(),
            start=serializer.validated_data["scheduled_start"],
            end=serializer.validated_data["scheduled_end"],
        )
        return self._respond(work_order)

    @extend_schema(request=AssignInputSerializer, responses=WorkOrderDetailSerializer)
    @action(detail=True, methods=["post"])
    def assign(self, request, org_slug, pk):
        serializer = AssignInputSerializer(data=request.data, context=self.get_serializer_context())
        serializer.is_valid(raise_exception=True)
        work_order = services.assign(
            self.membership, self.get_object(), technician=serializer.validated_data["technician"]
        )
        return self._respond(work_order)

    @extend_schema(request=None, responses=WorkOrderDetailSerializer)
    @action(detail=True, methods=["post"])
    def unassign(self, request, org_slug, pk):
        return self._respond(services.unassign(self.membership, self.get_object()))

    def _simple(self, request, name):
        serializer = ActionInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        work_order = services.perform(self.membership, self.get_object(), name, **serializer.validated_data)
        return self._respond(work_order)

    @extend_schema(request=ActionInputSerializer, responses=WorkOrderDetailSerializer)
    @action(detail=True, methods=["post"], url_path="start")
    def start(self, request, org_slug, pk):
        return self._simple(request, "start")

    @extend_schema(request=ActionInputSerializer, responses=WorkOrderDetailSerializer)
    @action(detail=True, methods=["post"], url_path="pause")
    def pause(self, request, org_slug, pk):
        return self._simple(request, "pause")

    @extend_schema(request=ActionInputSerializer, responses=WorkOrderDetailSerializer)
    @action(detail=True, methods=["post"], url_path="resume")
    def resume(self, request, org_slug, pk):
        return self._simple(request, "resume")

    @extend_schema(request=ActionInputSerializer, responses=WorkOrderDetailSerializer)
    @action(detail=True, methods=["post"], url_path="submit")
    def submit(self, request, org_slug, pk):
        return self._simple(request, "submit")

    @extend_schema(request=ActionInputSerializer, responses=WorkOrderDetailSerializer)
    @action(detail=True, methods=["post"], url_path="request-rework")
    def request_rework(self, request, org_slug, pk):
        return self._simple(request, "request_rework")

    @extend_schema(request=ActionInputSerializer, responses=WorkOrderDetailSerializer)
    @action(detail=True, methods=["post"], url_path="approve")
    def approve(self, request, org_slug, pk):
        return self._simple(request, "approve")

    @extend_schema(request=ActionInputSerializer, responses=WorkOrderDetailSerializer)
    @action(detail=True, methods=["post"], url_path="close")
    def close(self, request, org_slug, pk):
        return self._simple(request, "close")

    @extend_schema(request=ActionInputSerializer, responses=WorkOrderDetailSerializer)
    @action(detail=True, methods=["post"], url_path="cancel")
    def cancel(self, request, org_slug, pk):
        return self._simple(request, "cancel")

    @extend_schema(request=LaborEntrySerializer, responses={201: LaborEntrySerializer})
    @action(detail=True, methods=["post"])
    def labor(self, request, org_slug, pk):
        serializer = LaborEntrySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        entry = services.add_labor(self.membership, self.get_object(), **serializer.validated_data)
        return Response(LaborEntrySerializer(entry).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=MaterialEntrySerializer, responses={201: MaterialEntrySerializer})
    @action(detail=True, methods=["post"])
    def materials(self, request, org_slug, pk):
        serializer = MaterialEntrySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        entry = services.add_material(self.membership, self.get_object(), **serializer.validated_data)
        return Response(MaterialEntrySerializer(entry).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=WorkNoteSerializer, responses={201: WorkNoteSerializer})
    @action(detail=True, methods=["post"])
    def notes(self, request, org_slug, pk):
        serializer = WorkNoteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        note = services.add_note(self.membership, self.get_object(), body=serializer.validated_data["body"])
        return Response(WorkNoteSerializer(note).data, status=status.HTTP_201_CREATED)


class OverviewView(OrgScopedMixin, APIView):
    """Live operational queues for the dashboard. Every number is a real count, no projections."""

    required_roles = {"get": MANAGERS}

    @extend_schema(responses={200: None})
    def get(self, request, org_slug):
        org = self.organization
        now = timezone.now()
        today_start = datetime.combine(timezone.localdate(), time.min, timezone.get_current_timezone())
        today_end = datetime.combine(timezone.localdate(), time.max, timezone.get_current_timezone())
        wos = WorkOrder.objects.filter(organization=org)
        requests = ServiceRequest.objects.filter(organization=org)
        return Response(
            {
                "requests_open": requests.filter(status=RequestStatus.OPEN).count(),
                "requests_estimating": requests.filter(status=RequestStatus.ESTIMATING).count(),
                "estimates_awaiting_approval": Estimate.objects.filter(
                    organization=org, status=EstimateStatus.SUBMITTED
                ).count(),
                "estimates_ready_to_convert": Estimate.objects.filter(
                    organization=org, status=EstimateStatus.APPROVED, work_order__isnull=True
                ).count(),
                "work_orders_unscheduled": wos.filter(status=WorkOrderStatus.DRAFT).count(),
                "work_orders_unassigned": wos.filter(status=WorkOrderStatus.SCHEDULED).count(),
                "work_orders_in_progress": wos.filter(
                    status__in=[WorkOrderStatus.IN_PROGRESS, WorkOrderStatus.ON_HOLD]
                ).count(),
                "work_orders_awaiting_review": wos.filter(status=WorkOrderStatus.AWAITING_REVIEW).count(),
                "work_orders_today": wos.filter(scheduled_start__lte=today_end, scheduled_end__gte=today_start)
                .exclude(status=WorkOrderStatus.CANCELLED)
                .count(),
                "work_orders_overdue": wos.filter(
                    scheduled_end__lt=now,
                    status__in=[
                        WorkOrderStatus.SCHEDULED,
                        WorkOrderStatus.ASSIGNED,
                        WorkOrderStatus.IN_PROGRESS,
                        WorkOrderStatus.ON_HOLD,
                    ],
                ).count(),
            }
        )


@extend_schema(
    parameters=[OpenApiParameter("technician", str), OpenApiParameter("from", str), OpenApiParameter("to", str)]
)
class TimeOffViewSet(OrgScopedMixin, mixins.ListModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    queryset = TimeOff.objects.none()
    serializer_class = TimeOffSerializer
    required_roles = {"*": MANAGERS}

    def get_queryset(self):
        qs = TimeOff.objects.filter(organization=self.organization, cancelled_at__isnull=True).select_related(
            "technician__user"
        )
        params = self.request.query_params
        technician = uuid_param(params, "technician")
        if technician:
            qs = qs.filter(technician_id=technician)
        tz = timezone.get_current_timezone()
        start = _date_param(params, "from")
        if start:
            qs = qs.filter(ends_at__gt=datetime.combine(start, time.min, tz))
        end = _date_param(params, "to")
        if end:
            qs = qs.filter(starts_at__lte=datetime.combine(end, time.max, tz))
        return qs

    def perform_create(self, serializer):
        serializer.instance = services.add_time_off(self.membership, **serializer.validated_data)

    @extend_schema(request=None, responses=TimeOffSerializer)
    @action(detail=True, methods=["post"])
    def cancel(self, request, org_slug, pk):
        return Response(TimeOffSerializer(services.cancel_time_off(self.membership, self.get_object())).data)


class ScheduleView(OrgScopedMixin, APIView):
    """Everything the schedule board needs for a date range in one call: technicians, their jobs
    and their time off."""

    required_roles = {"get": MANAGERS}

    @extend_schema(
        parameters=[OpenApiParameter("date", str, description="YYYY-MM-DD"), OpenApiParameter("days", int)],
        responses={200: None},
    )
    def get(self, request, org_slug):
        from apps.identity.serializers import MemberSerializer

        day = _date_param(request.query_params, "date") or timezone.localdate()
        try:
            days = max(1, min(int(request.query_params.get("days", 1)), 7))
        except ValueError as exc:
            raise ValidationError({"days": ["Use a whole number of days (1–7)."]}) from exc
        tz = timezone.get_current_timezone()
        start = datetime.combine(day, time.min, tz)
        end = start + timedelta(days=days)
        technicians = (
            Membership.objects.filter(organization=self.organization, role=Role.TECHNICIAN, is_active=True)
            .select_related("user")
            .order_by("user__full_name")
        )
        jobs = (
            WorkOrder.objects.filter(organization=self.organization, scheduled_start__lt=end, scheduled_end__gt=start)
            .exclude(status=WorkOrderStatus.CANCELLED)
            .select_related("service_request__customer", "service_request__location", "assigned_technician__user")
        )
        leave = TimeOff.objects.filter(
            organization=self.organization, cancelled_at__isnull=True, starts_at__lt=end, ends_at__gt=start
        ).select_related("technician__user")
        return Response(
            {
                "from": start.isoformat(),
                "to": end.isoformat(),
                "technicians": MemberSerializer(technicians, many=True).data,
                "work_orders": WorkOrderListSerializer(jobs, many=True).data,
                "time_off": TimeOffSerializer(leave, many=True).data,
            }
        )
