from rest_framework import serializers

from .models import Customer, ServiceLocation
from .normalize import clean_text, normalize_phone


class ServiceLocationSerializer(serializers.ModelSerializer):
    one_line = serializers.CharField(read_only=True)

    class Meta:
        model = ServiceLocation
        fields = [
            "id",
            "label",
            "address_line1",
            "address_line2",
            "city",
            "region",
            "postal_code",
            "access_notes",
            "is_archived",
            "one_line",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]

    def validate(self, attrs):
        for key in ("label", "address_line1", "address_line2", "city", "region", "postal_code"):
            if key in attrs:
                attrs[key] = clean_text(attrs[key])
        for key in ("label", "address_line1", "city"):
            if key in attrs and not attrs[key]:
                raise serializers.ValidationError({key: ["This field may not be blank."]})
        customer = self.context.get("customer")
        label = attrs.get("label")
        if customer and label:
            clash = ServiceLocation.objects.filter(customer=customer, label__iexact=label)
            if self.instance:
                clash = clash.exclude(pk=self.instance.pk)
            if clash.exists():
                raise serializers.ValidationError({"label": ["This customer already has a location with this label."]})
        return attrs


class CustomerSerializer(serializers.ModelSerializer):
    locations = ServiceLocationSerializer(many=True, read_only=True)
    # Accepted on create only: lets the "new customer" form create the first site in one call.
    initial_location = ServiceLocationSerializer(write_only=True, required=False)

    class Meta:
        model = Customer
        fields = [
            "id",
            "name",
            "company_name",
            "email",
            "phone",
            "notes",
            "is_archived",
            "locations",
            "initial_location",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_name(self, value):
        value = clean_text(value)
        if not value:
            raise serializers.ValidationError("This field may not be blank.")
        return value

    def validate_company_name(self, value):
        return clean_text(value)

    def validate_email(self, value):
        return (value or "").strip().lower()

    def validate_phone(self, value):
        try:
            return normalize_phone(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc)) from exc

    def validate(self, attrs):
        if self.instance is not None and "initial_location" in attrs:
            raise serializers.ValidationError({"initial_location": ["Only allowed when creating a customer."]})
        return attrs


class CustomerSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = Customer
        fields = ["id", "name", "company_name", "email", "phone"]
