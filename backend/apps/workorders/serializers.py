from django.utils import timezone
from rest_framework import serializers

from apps.core.tenancy import OrgScopedRelatedField
from apps.identity.models import Membership, Role
from apps.servicedesk.serializers import MembershipRefSerializer

from . import state
from .models import LaborEntry, MaterialEntry, TimeOff, WorkNote, WorkOrder, WorkOrderStatus, WorkOrderTransition

OVERDUE_STATES = {
    WorkOrderStatus.SCHEDULED,
    WorkOrderStatus.ASSIGNED,
    WorkOrderStatus.IN_PROGRESS,
    WorkOrderStatus.ON_HOLD,
}


class WorkOrderListSerializer(serializers.ModelSerializer):
    reference = serializers.CharField(read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    customer_name = serializers.CharField(source="service_request.customer.name", read_only=True)
    location_summary = serializers.SerializerMethodField()
    technician = MembershipRefSerializer(source="assigned_technician", read_only=True)
    is_overdue = serializers.SerializerMethodField()

    class Meta:
        model = WorkOrder
        fields = [
            "id",
            "reference",
            "number",
            "title",
            "status",
            "status_display",
            "priority",
            "customer_name",
            "location_summary",
            "technician",
            "scheduled_start",
            "scheduled_end",
            "is_overdue",
            "created_at",
        ]

    def get_location_summary(self, obj) -> str:
        location = obj.service_request.location
        return f"{location.address_line1}, {location.city}"

    def get_is_overdue(self, obj) -> bool:
        return bool(obj.scheduled_end and obj.status in OVERDUE_STATES and obj.scheduled_end < timezone.now())


class LaborEntrySerializer(serializers.ModelSerializer):
    technician = MembershipRefSerializer(read_only=True)

    class Meta:
        model = LaborEntry
        fields = ["id", "work_date", "hours", "description", "technician", "created_at"]
        read_only_fields = ["id", "technician", "created_at"]

    def validate_hours(self, value):
        if not 0 < value <= 24:
            raise serializers.ValidationError("Must be more than 0 and at most 24.")
        return value


class MaterialEntrySerializer(serializers.ModelSerializer):
    recorded_by = MembershipRefSerializer(read_only=True)

    class Meta:
        model = MaterialEntry
        fields = ["id", "description", "quantity", "unit", "recorded_by", "created_at"]
        read_only_fields = ["id", "recorded_by", "created_at"]

    def validate_quantity(self, value):
        if value <= 0:
            raise serializers.ValidationError("Must be greater than zero.")
        return value


class WorkNoteSerializer(serializers.ModelSerializer):
    author = MembershipRefSerializer(read_only=True)

    class Meta:
        model = WorkNote
        fields = ["id", "body", "author", "created_at"]
        read_only_fields = ["id", "author", "created_at"]

    def validate_body(self, value):
        if not value.strip():
            raise serializers.ValidationError("This field may not be blank.")
        return value


class TransitionSerializer(serializers.ModelSerializer):
    actor = MembershipRefSerializer(read_only=True)

    class Meta:
        model = WorkOrderTransition
        fields = ["id", "action", "from_status", "to_status", "reason", "actor", "created_at"]


class WorkOrderDetailSerializer(WorkOrderListSerializer):
    service_request = serializers.SerializerMethodField()
    estimate = serializers.SerializerMethodField()
    customer = serializers.SerializerMethodField()
    location = serializers.SerializerMethodField()
    labor_entries = LaborEntrySerializer(many=True, read_only=True)
    material_entries = MaterialEntrySerializer(many=True, read_only=True)
    notes = WorkNoteSerializer(many=True, read_only=True)
    transitions = TransitionSerializer(many=True, read_only=True)
    allowed_actions = serializers.SerializerMethodField()
    can_record_work = serializers.SerializerMethodField()
    can_add_note = serializers.SerializerMethodField()
    invoice = serializers.SerializerMethodField()

    class Meta(WorkOrderListSerializer.Meta):
        fields = [
            *WorkOrderListSerializer.Meta.fields,
            "description",
            "service_request",
            "estimate",
            "customer",
            "location",
            "started_at",
            "submitted_at",
            "completed_at",
            "completion_notes",
            "cancel_reason",
            "labor_entries",
            "material_entries",
            "notes",
            "transitions",
            "allowed_actions",
            "can_record_work",
            "can_add_note",
            "invoice",
            "updated_at",
        ]

    def _membership(self):
        return self.context["membership"]

    def _is_manager(self) -> bool:
        return self._membership().role in (Role.OWNER, Role.MANAGER)

    def get_service_request(self, obj) -> dict:
        return {"id": str(obj.service_request_id), "reference": obj.service_request.reference}

    def get_estimate(self, obj) -> dict | None:
        # Prices are commercial data: technicians don't need them to do the job.
        if obj.estimate_id is None or not self._is_manager():
            return None
        return {"id": str(obj.estimate_id), "reference": obj.estimate.reference}

    def get_invoice(self, obj) -> dict | None:
        """The invoice that is not void, for managers: closing is gated on it being paid (ADR-0008)."""
        if not self._is_manager():
            return None
        invoice = obj.invoices.exclude(status="void").first()
        if invoice is None:
            return None
        return {"id": str(invoice.pk), "reference": invoice.reference, "status": invoice.status}

    def get_customer(self, obj) -> dict:
        customer = obj.service_request.customer
        data = {
            "id": str(customer.pk),
            "name": customer.name,
            "company_name": customer.company_name,
            "phone": customer.phone,
        }
        if self._is_manager():
            data["email"] = customer.email
        return data

    def get_location(self, obj) -> dict:
        location = obj.service_request.location
        return {
            "id": str(location.pk),
            "label": location.label,
            "one_line": location.one_line,
            "access_notes": location.access_notes,
        }

    def get_allowed_actions(self, obj) -> list[str]:
        return state.allowed_actions(obj, self._membership())

    def get_can_record_work(self, obj) -> bool:
        return state.can_record_work(obj, self._membership())

    def get_can_add_note(self, obj) -> bool:
        return state.can_add_note(obj, self._membership())


class ScheduleInputSerializer(serializers.Serializer):
    scheduled_start = serializers.DateTimeField()
    scheduled_end = serializers.DateTimeField()


class AssignInputSerializer(serializers.Serializer):
    technician = OrgScopedRelatedField(model=Membership, extra_filter={"is_active": True})


class ActionInputSerializer(serializers.Serializer):
    reason = serializers.CharField(allow_blank=True, default="")
    completion_notes = serializers.CharField(allow_blank=True, default="")


class TimeOffSerializer(serializers.ModelSerializer):
    technician = OrgScopedRelatedField(model=Membership, extra_filter={"is_active": True, "role": Role.TECHNICIAN})
    technician_name = serializers.CharField(source="technician.user.full_name", read_only=True)

    class Meta:
        model = TimeOff
        fields = ["id", "technician", "technician_name", "starts_at", "ends_at", "reason", "created_at", "cancelled_at"]
        read_only_fields = ["id", "created_at", "cancelled_at"]

    def validate(self, attrs):
        if attrs["ends_at"] <= attrs["starts_at"]:
            raise serializers.ValidationError({"ends_at": ["Must be after the start."]})
        if not attrs["reason"].strip():
            raise serializers.ValidationError({"reason": ["This field may not be blank."]})
        return attrs
