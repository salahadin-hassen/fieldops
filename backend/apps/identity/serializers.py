from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from .models import Invitation, Membership, Organization, Role, User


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


class InvitationSerializer(serializers.ModelSerializer):
    """An invitation as its organization's owners see it."""

    status = serializers.CharField(read_only=True)
    invited_by_name = serializers.CharField(source="invited_by.user.full_name", read_only=True)

    class Meta:
        model = Invitation
        fields = [
            "id",
            "email",
            "role",
            "status",
            "invited_by_name",
            "created_at",
            "expires_at",
            "sent_count",
            "accepted_at",
            "revoked_at",
        ]
        read_only_fields = fields


class InvitationCreatedSerializer(InvitationSerializer):
    """Returned once, on create or resend: the link, so the owner can also share it directly."""

    invite_url = serializers.CharField(read_only=True)

    class Meta(InvitationSerializer.Meta):
        fields = [*InvitationSerializer.Meta.fields, "invite_url"]
        read_only_fields = fields


class InviteSerializer(serializers.Serializer):
    email = serializers.EmailField()
    role = serializers.ChoiceField(choices=Role.choices)


class InvitationPreviewSerializer(serializers.Serializer):
    """What someone holding the link may see before accepting."""

    organization_name = serializers.CharField(source="organization.name")
    email = serializers.EmailField()
    role = serializers.CharField()
    invited_by_name = serializers.CharField(source="invited_by.user.full_name")
    expires_at = serializers.DateTimeField()
    has_account = serializers.BooleanField()


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(trim_whitespace=False, style={"input_type": "password"})


class SignUpSerializer(serializers.Serializer):
    """Either start a new organization (`email` + `organization_name`) or join one through an
    invitation (`invitation_token`; the email then comes from the invitation)."""

    full_name = serializers.CharField(max_length=150)
    email = serializers.EmailField(required=False)
    password = serializers.CharField(trim_whitespace=False, write_only=True)
    organization_name = serializers.CharField(max_length=150, required=False)
    invitation_token = serializers.CharField(max_length=100, required=False)

    def validate(self, attrs):
        if not attrs.get("invitation_token"):
            missing = {f: ["This field is required."] for f in ("email", "organization_name") if not attrs.get(f)}
            if missing:
                raise serializers.ValidationError(missing)
        try:
            validate_password(attrs["password"], User(email=attrs.get("email", ""), full_name=attrs["full_name"]))
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": list(exc.messages)}) from exc
        return attrs


class CreateOrganizationSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=150)
