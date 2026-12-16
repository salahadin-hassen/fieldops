from django.contrib.auth import authenticate, login, logout
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, permissions, status, viewsets
from rest_framework.authentication import SessionAuthentication
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.core.errors import BusinessRuleViolation
from apps.core.tenancy import EVERYONE, MANAGERS, OWNERS, OrgScopedMixin

from . import services
from .models import Membership, Role
from .serializers import (
    AddMemberSerializer,
    CreateOrganizationSerializer,
    LoginSerializer,
    MemberSerializer,
    MyMembershipSerializer,
    OrganizationSerializer,
    SignUpSerializer,
    UserSerializer,
)


def _me_payload(user) -> dict:
    memberships = (
        Membership.objects.filter(user=user, is_active=True)
        .select_related("organization")
        .order_by("organization__name")
    )
    return {"user": UserSerializer(user).data, "memberships": MyMembershipSerializer(memberships, many=True).data}


@method_decorator(ensure_csrf_cookie, name="dispatch")
class CsrfView(APIView):
    """Sets the csrftoken cookie for the SPA. Safe to call repeatedly."""

    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    @extend_schema(responses={204: None})
    def get(self, request):
        get_token(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class CsrfEnforcedForAnonymousMixin:
    """DRF only enforces CSRF for requests that *are* session-authenticated, so anonymous
    endpoints that create a session (login, signup) would otherwise accept cross-site POSTs:
    a "login CSRF" that silently signs the victim into an attacker's account."""

    def initial(self, request, *args, **kwargs):
        SessionAuthentication().enforce_csrf(request)
        super().initial(request, *args, **kwargs)


class LoginView(CsrfEnforcedForAnonymousMixin, APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"

    @extend_schema(request=LoginSerializer, responses={200: None})
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = authenticate(
            request, username=serializer.validated_data["email"].lower(), password=serializer.validated_data["password"]
        )
        if user is None:
            # One message for unknown email, wrong password and inactive user: no account enumeration.
            raise BusinessRuleViolation("Invalid email or password.", code="invalid_credentials")
        login(request, user)  # rotates the session key
        return Response(_me_payload(user))


class LogoutView(APIView):
    @extend_schema(request=None, responses={204: None})
    def post(self, request):
        logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class SignUpView(CsrfEnforcedForAnonymousMixin, APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"

    @extend_schema(request=SignUpSerializer, responses={201: None})
    def post(self, request):
        serializer = SignUpSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user, _ = services.sign_up(**serializer.validated_data)
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        return Response(_me_payload(user), status=status.HTTP_201_CREATED)


class MeView(APIView):
    @extend_schema(responses={200: None})
    def get(self, request):
        return Response(_me_payload(request.user))


class OrganizationListView(APIView):
    """POST creates a new organization owned by the caller (e.g. a second business)."""

    @extend_schema(request=CreateOrganizationSerializer, responses={201: MyMembershipSerializer})
    def post(self, request):
        serializer = CreateOrganizationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        membership = services.create_organization(request.user, name=serializer.validated_data["name"])
        return Response(MyMembershipSerializer(membership).data, status=status.HTTP_201_CREATED)


class OrganizationDetailView(OrgScopedMixin, APIView):
    required_roles = {"get": EVERYONE, "patch": OWNERS}

    @extend_schema(responses=OrganizationSerializer)
    def get(self, request, org_slug):
        return Response(OrganizationSerializer(self.organization).data)

    @extend_schema(request=OrganizationSerializer, responses=OrganizationSerializer)
    def patch(self, request, org_slug):
        from django.db import transaction

        from apps.audit.services import record

        serializer = OrganizationSerializer(self.organization, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            organization = serializer.save()
            record(
                self.membership,
                "organization.updated",
                organization,
                label=organization.name,
                changes={"fields": sorted(serializer.validated_data)},
            )
        return Response(OrganizationSerializer(organization).data)


class MemberViewSet(OrgScopedMixin, mixins.ListModelMixin, mixins.UpdateModelMixin, viewsets.GenericViewSet):
    queryset = Membership.objects.none()
    serializer_class = MemberSerializer
    required_roles = {"list": MANAGERS, "create": OWNERS, "partial_update": OWNERS}
    http_method_names = ["get", "post", "patch"]

    def get_queryset(self):
        qs = (
            Membership.objects.filter(organization=self.organization).select_related("user").order_by("user__full_name")
        )
        if self.request.query_params.get("active") == "true":
            qs = qs.filter(is_active=True)
        role = self.request.query_params.get("role")
        if role in Role.values:
            qs = qs.filter(role=role)
        return qs

    @extend_schema(request=AddMemberSerializer, responses={201: MemberSerializer})
    def create(self, request, org_slug):
        serializer = AddMemberSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        membership = services.add_member(self.membership, **serializer.validated_data)
        return Response(MemberSerializer(membership).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, org_slug, pk):
        serializer = MemberSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        membership = services.update_member(
            self.membership,
            self.get_object(),
            role=serializer.validated_data.get("role"),
            is_active=serializer.validated_data.get("is_active"),
        )
        return Response(MemberSerializer(membership).data)
