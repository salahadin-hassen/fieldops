from decimal import Decimal

from rest_framework import serializers

from apps.servicedesk.serializers import MembershipRefSerializer

from .models import Invoice, InvoiceLine, Payment, PaymentMethod


class InvoiceLineSerializer(serializers.ModelSerializer):
    total = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)

    class Meta:
        model = InvoiceLine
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


class PaymentSerializer(serializers.ModelSerializer):
    recorded_by = MembershipRefSerializer(read_only=True)
    voided_by = MembershipRefSerializer(read_only=True)

    class Meta:
        model = Payment
        fields = [
            "id",
            "amount",
            "method",
            "reference",
            "received_on",
            "recorded_by",
            "created_at",
            "voided_at",
            "voided_by",
            "void_reason",
        ]


class RecordPaymentSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"))
    method = serializers.ChoiceField(choices=PaymentMethod.choices)
    reference = serializers.CharField(max_length=100, allow_blank=True, default="")
    received_on = serializers.DateField()


class InvoiceTotalsSerializer(serializers.Serializer):
    labor = serializers.DecimalField(max_digits=12, decimal_places=2)
    materials = serializers.DecimalField(max_digits=12, decimal_places=2)
    subtotal = serializers.DecimalField(max_digits=12, decimal_places=2)
    discount = serializers.DecimalField(max_digits=12, decimal_places=2)
    tax = serializers.DecimalField(max_digits=12, decimal_places=2)
    total = serializers.DecimalField(max_digits=12, decimal_places=2)
    paid = serializers.DecimalField(max_digits=12, decimal_places=2)
    balance = serializers.DecimalField(max_digits=12, decimal_places=2)


class InvoiceSerializer(serializers.ModelSerializer):
    reference = serializers.CharField(read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    work_order = serializers.SerializerMethodField()
    customer = serializers.SerializerMethodField()
    lines = InvoiceLineSerializer(many=True, read_only=True)
    payments = PaymentSerializer(many=True, read_only=True)
    totals = serializers.SerializerMethodField()
    is_overdue = serializers.SerializerMethodField()

    class Meta:
        model = Invoice
        fields = [
            "id",
            "reference",
            "number",
            "status",
            "status_display",
            "work_order",
            "customer",
            "tax_rate",
            "discount",
            "notes",
            "due_date",
            "bill_to_name",
            "bill_to_address",
            "bill_to_email",
            "issued_at",
            "paid_at",
            "void_reason",
            "lines",
            "payments",
            "totals",
            "is_overdue",
            "created_at",
        ]

    def get_work_order(self, obj) -> dict:
        wo = obj.work_order
        return {"id": str(wo.pk), "reference": wo.reference, "title": wo.title, "status": wo.status}

    def get_customer(self, obj) -> dict:
        customer = obj.work_order.service_request.customer
        return {"id": str(customer.pk), "name": customer.name}

    def get_totals(self, obj) -> dict:
        return InvoiceTotalsSerializer(obj.totals()).data

    def get_is_overdue(self, obj) -> bool:
        from django.utils import timezone

        return obj.status == "issued" and obj.due_date is not None and obj.due_date < timezone.localdate()


class InvoiceListSerializer(InvoiceSerializer):
    class Meta(InvoiceSerializer.Meta):
        fields = [
            "id",
            "reference",
            "status",
            "status_display",
            "work_order",
            "customer",
            "due_date",
            "issued_at",
            "totals",
            "is_overdue",
            "created_at",
        ]


class InvoiceUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Invoice
        fields = ["tax_rate", "discount", "notes", "due_date"]

    def validate_tax_rate(self, value):
        if not 0 <= value <= 100:
            raise serializers.ValidationError("Must be between 0 and 100.")
        return value

    def validate_discount(self, value):
        if value < 0:
            raise serializers.ValidationError("Cannot be negative.")
        return value
