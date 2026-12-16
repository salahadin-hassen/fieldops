from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from .models import Membership, Organization, Role, User


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "email", "full_name"]


class OrganizationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Organization
        fields = ["id", "name", "slug", "timezone", "default_tax_rate", "payment_terms_days", "created_at"]
        read_only_fields = ["id", "slug", "created_at"]

    def validate_default_tax_rate(self, value):
        if not 0 <= value <= 100:
            raise serializers.ValidationError("Must be between 0 and 100.")
        return value


class MyMembershipSerializer(serializers.ModelSerializer):
    """A membership from the signed-in user's point of view."""

    organization = OrganizationSerializer(read_only=True)

    class Meta:
        model = Membership
        fields = ["id", "role", "organization"]


class MemberSerializer(serializers.ModelSerializer):
    """A membership from an organization's point of view."""

    user = UserSerializer(read_only=True)

    class Meta:
        model = Membership
        fields = ["id", "role", "is_active", "user", "created_at"]
        read_only_fields = ["id", "user", "created_at"]


class AddMemberSerializer(serializers.Serializer):
    email = serializers.EmailField()
    role = serializers.ChoiceField(choices=Role.choices)


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(trim_whitespace=False, style={"input_type": "password"})


class SignUpSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=150)
    email = serializers.EmailField()
    password = serializers.CharField(trim_whitespace=False, write_only=True)
    organization_name = serializers.CharField(max_length=150)

    def validate(self, attrs):
        try:
            validate_password(attrs["password"], User(email=attrs["email"], full_name=attrs["full_name"]))
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": list(exc.messages)}) from exc
        return attrs


class CreateOrganizationSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=150)
