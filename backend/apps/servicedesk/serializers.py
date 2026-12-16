from rest_framework import serializers

from apps.core.tenancy import OrgScopedRelatedField
from apps.customers.models import Customer, ServiceLocation
from apps.customers.serializers import CustomerSummarySerializer, ServiceLocationSerializer
from apps.identity.models import Membership, Role

from .models import ApprovalMethod, Estimate, EstimateDecision, EstimateLine, ServiceCategory, ServiceRequest


class ServiceCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = ServiceCategory
        fields = ["id", "name", "is_active"]
        read_only_fields = ["id"]


class MembershipRefSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(source="user.full_name", read_only=True)

    class Meta:
        model = Membership
        fields = ["id", "full_name", "role"]


class ServiceRequestSerializer(serializers.ModelSerializer):
    reference = serializers.CharField(read_only=True)
    customer = OrgScopedRelatedField(model=Customer)
    location = OrgScopedRelatedField(model=ServiceLocation)
    category = OrgScopedRelatedField(
        model=ServiceCategory, extra_filter={"is_active": True}, allow_null=True, required=False
    )
    owner = OrgScopedRelatedField(
        model=Membership,
        extra_filter={"is_active": True, "role__in": [Role.OWNER, Role.MANAGER]},
        allow_null=True,
        required=False,
    )
    customer_detail = CustomerSummarySerializer(source="customer", read_only=True)
    location_detail = ServiceLocationSerializer(source="location", read_only=True)
    category_name = serializers.CharField(source="category.name", read_only=True, default=None)
    owner_detail = MembershipRefSerializer(source="owner", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = ServiceRequest
        fields = [
            "id",
            "reference",
            "number",
            "status",
            "status_display",
            "title",
            "description",
            "priority",
            "customer",
            "customer_detail",
            "location",
            "location_detail",
            "category",
            "category_name",
            "owner",
            "owner_detail",
            "cancel_reason",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "number", "status", "cancel_reason", "created_at", "updated_at"]

    def validate_title(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("This field may not be blank.")
        return value

    def validate(self, attrs):
        if self.instance is not None and ("customer" in attrs or "location" in attrs):
            if attrs.get("customer", self.instance.customer) != self.instance.customer:
                raise serializers.ValidationError({"customer": ["The customer of a request cannot be changed."]})
        customer = attrs.get("customer") or (self.instance.customer if self.instance else None)
        location = attrs.get("location")
        if location is not None and customer is not None and location.customer_id != customer.pk:
            raise serializers.ValidationError({"location": ["Not a location of this customer."]})
        return attrs


class ReasonSerializer(serializers.Serializer):
    reason = serializers.CharField(allow_blank=True, default="")


class EstimateLineSerializer(serializers.ModelSerializer):
    total = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)

    class Meta:
        model = EstimateLine
        fields = ["id", "position", "kind", "description", "quantity", "unit_price", "total"]
        read_only_fields = ["id"]
        extra_kwargs = {"position": {"required": False}}

    def validate_quantity(self, value):
        if value <= 0:
            raise serializers.ValidationError("Must be greater than zero.")
        return value

    def validate_unit_price(self, value):
        if value < 0:
            raise serializers.ValidationError("Cannot be negative.")
        return value

    def validate_description(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("This field may not be blank.")
        return value


class EstimateDecisionSerializer(serializers.ModelSerializer):
    recorded_by = MembershipRefSerializer(read_only=True)

    class Meta:
        model = EstimateDecision
        fields = [
            "id",
            "outcome",
            "decided_by_name",
            "method",
            "reason",
            "total_at_decision",
            "recorded_by",
            "recorded_at",
        ]


class TotalsSerializer(serializers.Serializer):
    labor = serializers.DecimalField(max_digits=12, decimal_places=2)
    materials = serializers.DecimalField(max_digits=12, decimal_places=2)
    subtotal = serializers.DecimalField(max_digits=12, decimal_places=2)
    tax = serializers.DecimalField(max_digits=12, decimal_places=2)
    total = serializers.DecimalField(max_digits=12, decimal_places=2)


class EstimateSerializer(serializers.ModelSerializer):
    reference = serializers.CharField(read_only=True)
    service_request = OrgScopedRelatedField(model=ServiceRequest)
    service_request_reference = serializers.CharField(source="service_request.reference", read_only=True)
    customer = CustomerSummarySerializer(source="service_request.customer", read_only=True)
    lines = EstimateLineSerializer(many=True, read_only=True)
    decisions = EstimateDecisionSerializer(many=True, read_only=True)
    totals = serializers.SerializerMethodField()
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    work_order = serializers.SerializerMethodField()
    created_by = MembershipRefSerializer(read_only=True)

    class Meta:
        model = Estimate
        fields = [
            "id",
            "reference",
            "number",
            "version",
            "status",
            "status_display",
            "service_request",
            "service_request_reference",
            "customer",
            "tax_rate",
            "notes",
            "lines",
            "totals",
            "decisions",
            "work_order",
            "previous_version",
            "created_by",
            "created_at",
            "submitted_at",
        ]
        read_only_fields = ["id", "number", "version", "status", "previous_version", "created_at", "submitted_at"]

    def get_totals(self, obj) -> dict:
        return TotalsSerializer(obj.totals()).data

    def get_work_order(self, obj) -> dict | None:
        work_order = getattr(obj, "work_order", None)
        return {"id": str(work_order.pk), "reference": work_order.reference} if work_order else None

    def validate_tax_rate(self, value):
        if not 0 <= value <= 100:
            raise serializers.ValidationError("Must be between 0 and 100.")
        return value


class EstimateCreateSerializer(serializers.Serializer):
    """Input for creating an estimate. A plain Serializer on purpose: a ModelSerializer would
    auto-generate a validator from uniq_live_estimate_per_request and answer a generic 400,
    while the service answers 409 already_exists with the id of the open estimate."""

    service_request = OrgScopedRelatedField(model=ServiceRequest)
    tax_rate = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=0, max_value=100, required=False)
    notes = serializers.CharField(allow_blank=True, required=False, default="")


class EstimateUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Estimate
        fields = ["tax_rate", "notes"]

    validate_tax_rate = EstimateSerializer.validate_tax_rate


class DecisionInputSerializer(serializers.Serializer):
    decided_by_name = serializers.CharField(max_length=150)
    method = serializers.ChoiceField(choices=ApprovalMethod.choices)
    reason = serializers.CharField(allow_blank=True, default="")


class EstimateSummarySerializer(serializers.ModelSerializer):
    reference = serializers.CharField(read_only=True)
    total = serializers.SerializerMethodField()

    class Meta:
        model = Estimate
        fields = ["id", "reference", "version", "status", "total", "created_at"]

    def get_total(self, obj) -> str:
        return str(obj.totals()["total"])
