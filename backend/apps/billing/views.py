from django.db.models import Prefetch
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.core.idempotency import idempotent
from apps.core.params import uuid_param
from apps.core.tenancy import MANAGERS, OrgScopedMixin, OrgScopedRelatedField
from apps.servicedesk.serializers import ReasonSerializer
from apps.workorders.models import WorkOrder

from . import services
from .models import Invoice, InvoiceLine, InvoiceStatus, Payment
from .serializers import (
    InvoiceLineSerializer,
    InvoiceListSerializer,
    InvoiceSerializer,
    InvoiceUpdateSerializer,
    RecordPaymentSerializer,
)


class CreateInvoiceSerializer(serializers.Serializer):
    work_order = OrgScopedRelatedField(model=WorkOrder)


@extend_schema(
    parameters=[
        OpenApiParameter("status", str, description="draft, issued, paid, void, or 'unpaid' (issued)"),
        OpenApiParameter("work_order", str),
        OpenApiParameter("customer", str),
    ]
)
class InvoiceViewSet(OrgScopedMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """Billing is commercial data: owners and managers only."""

    queryset = Invoice.objects.none()
    required_roles = {"*": MANAGERS}

    def get_serializer_class(self):
        return InvoiceListSerializer if self.action == "list" else InvoiceSerializer

    def get_queryset(self):
        qs = (
            Invoice.objects.filter(organization=self.organization)
            .select_related("work_order__service_request__customer")
            .prefetch_related(
                "lines",
                Prefetch("payments", Payment.objects.select_related("recorded_by__user", "voided_by__user")),
            )
        )
        params = self.request.query_params
        wanted = params.get("status")
        if wanted == "unpaid":
            qs = qs.filter(status=InvoiceStatus.ISSUED)
        elif wanted in InvoiceStatus.values:
            qs = qs.filter(status=wanted)
        for param, field in (("work_order", "work_order_id"), ("customer", "work_order__service_request__customer_id")):
            value = uuid_param(params, param)
            if value:
                qs = qs.filter(**{field: value})
        return qs

    def _respond(self, invoice, code=status.HTTP_200_OK):
        return Response(InvoiceSerializer(self.get_queryset().get(pk=invoice.pk)).data, status=code)

    @extend_schema(request=CreateInvoiceSerializer, responses={201: InvoiceSerializer})
    def create(self, request, org_slug):
        serializer = CreateInvoiceSerializer(data=request.data, context=self.get_serializer_context())
        serializer.is_valid(raise_exception=True)
        invoice = services.create_invoice(self.membership, serializer.validated_data["work_order"])
        return self._respond(invoice, status.HTTP_201_CREATED)

    @extend_schema(request=InvoiceUpdateSerializer, responses=InvoiceSerializer)
    def partial_update(self, request, org_slug, pk):
        serializer = InvoiceUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        return self._respond(services.update_invoice(self.membership, self.get_object(), **serializer.validated_data))

    @extend_schema(request=InvoiceLineSerializer, responses={201: InvoiceSerializer})
    @action(detail=True, methods=["post"], url_path="lines")
    def add_line(self, request, org_slug, pk):
        serializer = InvoiceLineSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        invoice = self.get_object()
        services.add_line(self.membership, invoice, **serializer.validated_data)
        return self._respond(invoice, status.HTTP_201_CREATED)

    @extend_schema(request=InvoiceLineSerializer, responses=InvoiceSerializer)
    @action(detail=True, methods=["patch", "delete"], url_path=r"lines/(?P<line_id>[0-9a-f-]{36})")
    def line(self, request, org_slug, pk, line_id):
        invoice = self.get_object()
        line = get_object_or_404(InvoiceLine, pk=line_id, invoice=invoice, organization=self.organization)
        if request.method == "DELETE":
            services.delete_line(self.membership, line)
        else:
            serializer = InvoiceLineSerializer(line, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            services.update_line(self.membership, line, **serializer.validated_data)
        return self._respond(invoice)

    @extend_schema(request=None, responses=InvoiceSerializer)
    @action(detail=True, methods=["post"])
    def issue(self, request, org_slug, pk):
        return self._respond(services.issue_invoice(self.membership, self.get_object()))

    @extend_schema(request=ReasonSerializer, responses=InvoiceSerializer)
    @action(detail=True, methods=["post"])
    def void(self, request, org_slug, pk):
        serializer = ReasonSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return self._respond(services.void_invoice(self.membership, self.get_object(), **serializer.validated_data))

    @extend_schema(
        request=RecordPaymentSerializer,
        responses={201: InvoiceSerializer},
        parameters=[OpenApiParameter("Idempotency-Key", str, OpenApiParameter.HEADER, required=True)],
    )
    @action(detail=True, methods=["post"])
    def payments(self, request, org_slug, pk):
        """Record money received. Requires an Idempotency-Key header: a retried request with the
        same key replays the first response instead of recording the payment twice."""

        def operation():
            serializer = RecordPaymentSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            invoice = self.get_object()
            services.record_payment(self.membership, invoice, **serializer.validated_data)
            return self._respond(invoice, status.HTTP_201_CREATED)

        return idempotent(request, self.membership, operation)

    @extend_schema(request=ReasonSerializer, responses=InvoiceSerializer)
    @action(detail=True, methods=["post"], url_path=r"payments/(?P<payment_id>[0-9a-f-]{36})/void")
    def void_payment(self, request, org_slug, pk, payment_id):
        invoice = self.get_object()
        payment = get_object_or_404(Payment, pk=payment_id, invoice=invoice, organization=self.organization)
        serializer = ReasonSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.void_payment(self.membership, payment, **serializer.validated_data)
        return self._respond(invoice)
