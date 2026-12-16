from django.db.models import Q
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.core.tenancy import MANAGERS, OrgScopedMixin

from . import services
from .models import Customer, ServiceLocation
from .serializers import CustomerSerializer, ServiceLocationSerializer


@extend_schema(
    parameters=[
        OpenApiParameter("search", str, description="Matches name, company, email or phone."),
        OpenApiParameter("archived", bool, description="Include archived customers (default false)."),
    ]
)
class CustomerViewSet(
    OrgScopedMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """Customers are business-wide records: owners and managers only (technicians see customer
    details only through the work orders assigned to them)."""

    queryset = Customer.objects.none()  # schema introspection only; get_queryset() scopes by tenant
    serializer_class = CustomerSerializer
    required_roles = {"*": MANAGERS}
    http_method_names = ["get", "post", "patch"]

    def get_queryset(self):
        qs = Customer.objects.filter(organization=self.organization).prefetch_related("locations")
        params = self.request.query_params
        if self.action == "list" and params.get("archived") != "true":
            qs = qs.filter(is_archived=False)
        search = (params.get("search") or "").strip()
        if search:
            digits = "".join(ch for ch in search if ch.isdigit())
            match = Q(name__icontains=search) | Q(company_name__icontains=search) | Q(email__icontains=search)
            if len(digits) >= 3:
                match |= Q(phone__contains=digits)
            qs = qs.filter(match)
        return qs

    def perform_create(self, serializer):
        serializer.instance = services.create_customer(self.membership, **serializer.validated_data)

    def perform_update(self, serializer):
        serializer.instance = services.update_customer(
            self.membership, serializer.instance, **serializer.validated_data
        )

    @extend_schema(request=ServiceLocationSerializer, responses={201: ServiceLocationSerializer})
    @action(detail=True, methods=["post"], url_path="locations")
    def add_location(self, request, org_slug, pk):
        customer = self.get_object()
        serializer = ServiceLocationSerializer(
            data=request.data, context={**self.get_serializer_context(), "customer": customer}
        )
        serializer.is_valid(raise_exception=True)
        location = services.add_location(self.membership, customer, **serializer.validated_data)
        return Response(ServiceLocationSerializer(location).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=ServiceLocationSerializer, responses=ServiceLocationSerializer)
    @action(detail=True, methods=["patch"], url_path=r"locations/(?P<location_id>[0-9a-f-]{36})")
    def update_location(self, request, org_slug, pk, location_id):
        customer = self.get_object()
        location = get_object_or_404(ServiceLocation, pk=location_id, customer=customer, organization=self.organization)
        serializer = ServiceLocationSerializer(
            location, data=request.data, partial=True, context={**self.get_serializer_context(), "customer": customer}
        )
        serializer.is_valid(raise_exception=True)
        location = services.update_location(self.membership, location, **serializer.validated_data)
        return Response(ServiceLocationSerializer(location).data)
