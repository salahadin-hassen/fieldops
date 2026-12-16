from django.db.models import Q
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from apps.audit.models import AuditEvent
from apps.audit.serializers import AuditEventSerializer
from apps.core.params import uuid_param
from apps.core.tenancy import MANAGERS, OWNERS, OrgScopedMixin

from . import services
from .models import Estimate, EstimateLine, RequestStatus, ServiceCategory, ServiceRequest
from .serializers import (
    DecisionInputSerializer,
    EstimateCreateSerializer,
    EstimateLineSerializer,
    EstimateSerializer,
    EstimateSummarySerializer,
    EstimateUpdateSerializer,
    ReasonSerializer,
    ServiceCategorySerializer,
    ServiceRequestSerializer,
)


class ServiceCategoryViewSet(
    OrgScopedMixin, mixins.ListModelMixin, mixins.CreateModelMixin, mixins.UpdateModelMixin, viewsets.GenericViewSet
):
    queryset = ServiceCategory.objects.none()
    serializer_class = ServiceCategorySerializer
    required_roles = {"list": MANAGERS, "create": OWNERS, "partial_update": OWNERS}
    http_method_names = ["get", "post", "patch"]
    pagination_class = None

    def get_queryset(self):
        return ServiceCategory.objects.filter(organization=self.organization)

    def perform_create(self, serializer):
        name = serializer.validated_data["name"].strip()
        if ServiceCategory.objects.filter(organization=self.organization, name__iexact=name).exists():
            raise ValidationError({"name": ["A category with this name exists."]})
        serializer.save(organization=self.organization, name=name)


@extend_schema(
    parameters=[
        OpenApiParameter("status", str),
        OpenApiParameter("customer", str),
        OpenApiParameter("search", str),
    ]
)
class ServiceRequestViewSet(
    OrgScopedMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    queryset = ServiceRequest.objects.none()
    serializer_class = ServiceRequestSerializer
    required_roles = {"*": MANAGERS}
    http_method_names = ["get", "post", "patch"]

    def get_queryset(self):
        qs = ServiceRequest.objects.filter(organization=self.organization).select_related(
            "customer", "location", "category", "owner__user"
        )
        params = self.request.query_params
        if params.get("status") in RequestStatus.values:
            qs = qs.filter(status=params["status"])
        elif params.get("status") == "active":
            qs = qs.filter(status__in=[RequestStatus.OPEN, RequestStatus.ESTIMATING, RequestStatus.APPROVED])
        customer = uuid_param(params, "customer")
        if customer:
            qs = qs.filter(customer_id=customer)
        search = (params.get("search") or "").strip()
        if search:
            match = Q(title__icontains=search) | Q(customer__name__icontains=search)
            digits = search.upper().removeprefix("SR-")
            if digits.isdigit():
                match |= Q(number=int(digits))
            qs = qs.filter(match)
        return qs

    def perform_create(self, serializer):
        data = dict(serializer.validated_data)
        serializer.instance = services.create_service_request(
            self.membership, customer=data.pop("customer"), location=data.pop("location"), **data
        )

    def perform_update(self, serializer):
        serializer.instance = services.update_service_request(
            self.membership, serializer.instance, **serializer.validated_data
        )

    @extend_schema(request=ReasonSerializer, responses=ServiceRequestSerializer)
    @action(detail=True, methods=["post"])
    def cancel(self, request, org_slug, pk):
        serializer = ReasonSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        sr = services.cancel_service_request(
            self.membership, self.get_object(), reason=serializer.validated_data["reason"]
        )
        return Response(self.get_serializer(sr).data)

    @extend_schema(responses=EstimateSummarySerializer(many=True))
    @action(detail=True, methods=["get"])
    def estimates(self, request, org_slug, pk):
        sr = self.get_object()
        estimates = sr.estimates.prefetch_related("lines").order_by("number", "version")
        return Response(EstimateSummarySerializer(estimates, many=True).data)

    @extend_schema(responses=AuditEventSerializer(many=True))
    @action(detail=True, methods=["get"])
    def timeline(self, request, org_slug, pk):
        """Audit events for the request, its estimates, work orders and invoices, oldest first."""
        from apps.billing.models import Invoice  # billing depends on servicedesk, not the reverse

        sr = self.get_object()
        ids = [
            sr.pk,
            *sr.estimates.values_list("pk", flat=True),
            *sr.work_orders.values_list("pk", flat=True),
            *Invoice.objects.filter(work_order__service_request=sr).values_list("pk", flat=True),
        ]
        events = AuditEvent.objects.filter(organization=self.organization, target_id__in=ids).order_by("created_at")
        return Response(AuditEventSerializer(events, many=True).data)


class EstimateViewSet(OrgScopedMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    queryset = Estimate.objects.none()
    serializer_class = EstimateSerializer
    required_roles = {"*": MANAGERS}

    def get_queryset(self):
        qs = (
            Estimate.objects.filter(organization=self.organization)
            .select_related("service_request__customer", "work_order", "created_by__user")
            .prefetch_related("lines", "decisions__recorded_by__user")
        )
        sr = uuid_param(self.request.query_params, "service_request")
        if sr:
            qs = qs.filter(service_request_id=sr)
        status_filter = self.request.query_params.get("status")
        if status_filter:
            qs = qs.filter(status=status_filter)
        return qs

    def _respond(self, estimate, code=status.HTTP_200_OK):
        return Response(self.get_serializer(self.get_queryset().get(pk=estimate.pk)).data, status=code)

    @extend_schema(request=EstimateCreateSerializer, responses={201: EstimateSerializer})
    def create(self, request, org_slug):
        serializer = EstimateCreateSerializer(data=request.data, context=self.get_serializer_context())
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        estimate = services.create_estimate(
            self.membership, data["service_request"], notes=data.get("notes", ""), tax_rate=data.get("tax_rate")
        )
        return self._respond(estimate, status.HTTP_201_CREATED)

    @extend_schema(request=EstimateUpdateSerializer, responses=EstimateSerializer)
    def partial_update(self, request, org_slug, pk):
        serializer = EstimateUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        estimate = services.update_estimate(self.membership, self.get_object(), **serializer.validated_data)
        return self._respond(estimate)

    @extend_schema(request=EstimateLineSerializer, responses={201: EstimateSerializer})
    @action(detail=True, methods=["post"], url_path="lines")
    def add_line(self, request, org_slug, pk):
        serializer = EstimateLineSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        estimate = self.get_object()
        services.add_line(self.membership, estimate, **serializer.validated_data)
        return self._respond(estimate, status.HTTP_201_CREATED)

    @extend_schema(request=EstimateLineSerializer, responses=EstimateSerializer)
    @action(detail=True, methods=["patch", "delete"], url_path=r"lines/(?P<line_id>[0-9a-f-]{36})")
    def line(self, request, org_slug, pk, line_id):
        estimate = self.get_object()
        line = get_object_or_404(EstimateLine, pk=line_id, estimate=estimate, organization=self.organization)
        if request.method == "DELETE":
            services.delete_line(self.membership, line)
        else:
            serializer = EstimateLineSerializer(line, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            services.update_line(self.membership, line, **serializer.validated_data)
        return self._respond(estimate)

    @extend_schema(request=None, responses=EstimateSerializer)
    @action(detail=True, methods=["post"])
    def submit(self, request, org_slug, pk):
        return self._respond(services.submit_estimate(self.membership, self.get_object()))

    @extend_schema(request=None, responses=EstimateSerializer)
    @action(detail=True, methods=["post"])
    def withdraw(self, request, org_slug, pk):
        return self._respond(services.withdraw_estimate(self.membership, self.get_object()))

    @extend_schema(request=DecisionInputSerializer, responses=EstimateSerializer)
    @action(detail=True, methods=["post"])
    def approve(self, request, org_slug, pk):
        return self._decide(request, approve=True)

    @extend_schema(request=DecisionInputSerializer, responses=EstimateSerializer)
    @action(detail=True, methods=["post"])
    def reject(self, request, org_slug, pk):
        return self._decide(request, approve=False)

    def _decide(self, request, *, approve: bool):
        serializer = DecisionInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        estimate = services.decide_estimate(
            self.membership, self.get_object(), approve=approve, **serializer.validated_data
        )
        return self._respond(estimate)

    @extend_schema(request=None, responses={201: EstimateSerializer})
    @action(detail=True, methods=["post"])
    def revise(self, request, org_slug, pk):
        return self._respond(services.revise_estimate(self.membership, self.get_object()), status.HTTP_201_CREATED)

    @extend_schema(request=None, responses={201: None})
    @action(detail=True, methods=["post"], url_path="convert")
    def convert(self, request, org_slug, pk):
        """Create the work order for an approved estimate. Repeating the call returns 409 already_exists."""
        from apps.workorders.serializers import WorkOrderDetailSerializer

        work_order = services.convert_to_work_order(self.membership, self.get_object())
        context = self.get_serializer_context()
        return Response(WorkOrderDetailSerializer(work_order, context=context).data, status=status.HTTP_201_CREATED)
