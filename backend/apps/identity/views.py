import hashlib

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.core.cache import cache
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, permissions, status, viewsets
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import action
from rest_framework.exceptions import Throttled
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.core.errors import BusinessRuleViolation
from apps.core.tenancy import EVERYONE, MANAGERS, OWNERS, OrgScopedMixin

from . import invitations, services
from .models import Invitation, Membership, Role, User
from .serializers import (
    CreateOrganizationSerializer,
    InvitationCreatedSerializer,
    InvitationPreviewSerializer,
    InvitationSerializer,
    InviteSerializer,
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


class AccountLoginGuard:
    """Failed sign-ins per account, across all IPs (the `auth` throttle is per IP). Applied to
    every email, registered or not, so hitting the limit reveals nothing about the account."""

    LIMIT = int(settings.LOGIN_FAILURES_PER_ACCOUNT)
    WINDOW = 15 * 60

    def __init__(self, email: str):
        self.key = "login-fail:" + hashlib.sha256(email.encode()).hexdigest()

    def check(self) -> None:
        if cache.get(self.key, 0) >= self.LIMIT:
            raise Throttled(
                wait=self.WINDOW, detail="Too many failed sign-ins for this account. Try again in 15 minutes."
            )

    def failed(self) -> None:
        if cache.add(self.key, 1, self.WINDOW):
            return
        try:
            cache.incr(self.key)
        except ValueError:  # expired between add and incr
            cache.add(self.key, 1, self.WINDOW)

    def succeeded(self) -> None:
        cache.delete(self.key)


class LoginView(CsrfEnforcedForAnonymousMixin, APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"

    @extend_schema(request=LoginSerializer, responses={200: None})
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"].lower()
        guard = AccountLoginGuard(email)
        guard.check()
        user = authenticate(request, username=email, password=serializer.validated_data["password"])
        if user is None:
            guard.failed()
            # One message for unknown email, wrong password and inactive user: no account enumeration.
            raise BusinessRuleViolation("Invalid email or password.", code="invalid_credentials")
        guard.succeeded()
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
        data = dict(serializer.validated_data)
        token = data.pop("invitation_token", None)
        if token:
            user, _ = invitations.sign_up_and_accept(
                token=token, password=data["password"], full_name=data["full_name"]
            )
        else:
            user, _ = services.sign_up(**data)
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
    required_roles = {"list": MANAGERS, "partial_update": OWNERS}
    http_method_names = ["get", "patch"]  # people join through invitations (InvitationViewSet)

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


def _created(invitation: Invitation, token: str, code=status.HTTP_201_CREATED) -> Response:
    from apps.notifications.services import _app_url

    invitation.invite_url = _app_url(f"/invite/{token}")
    return Response(InvitationCreatedSerializer(invitation).data, status=code)


class InvitationViewSet(OrgScopedMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    """Owners invite people by email. The response is the same whether or not the email already
    has a FieldOps account."""

    queryset = Invitation.objects.none()
    serializer_class = InvitationSerializer
    required_roles = {"*": OWNERS}

    def get_throttles(self):
        throttles = super().get_throttles()
        if self.action in ("create", "resend"):  # each one sends an email
            self.throttle_scope = "invitation_send"
            throttles.append(ScopedRateThrottle())
        return throttles

    def get_queryset(self):
        qs = Invitation.objects.filter(organization=self.organization).select_related("invited_by__user")
        if self.request.query_params.get("open") == "true":
            qs = qs.filter(accepted_at__isnull=True, revoked_at__isnull=True)
        return qs

    @extend_schema(request=InviteSerializer, responses={201: InvitationCreatedSerializer})
    def create(self, request, org_slug):
        serializer = InviteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        invitation, token = invitations.invite(self.membership, **serializer.validated_data)
        return _created(invitation, token)

    @extend_schema(request=None, responses=InvitationCreatedSerializer)
    @action(detail=True, methods=["post"])
    def resend(self, request, org_slug, pk):
        invitation, token = invitations.resend(self.membership, self.get_object())
        return _created(invitation, token, status.HTTP_200_OK)

    @extend_schema(request=None, responses=InvitationSerializer)
    @action(detail=True, methods=["post"])
    def revoke(self, request, org_slug, pk):
        return Response(InvitationSerializer(invitations.revoke(self.membership, self.get_object())).data)


class InvitationLinkView(APIView):
    """GET /invitations/{token}/: what the link holder needs to decide how to accept."""

    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "invitation"

    @extend_schema(responses=InvitationPreviewSerializer)
    def get(self, request, token):
        invitation = invitations.find(token)
        invitation.has_account = User.objects.filter(email__iexact=invitation.email, is_active=True).exists()
        return Response(InvitationPreviewSerializer(invitation).data)


class InvitationAcceptView(APIView):
    """POST /invitations/{token}/accept/: join as the signed-in user (email must match)."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "invitation"

    @extend_schema(request=None, responses={200: MyMembershipSerializer})
    def post(self, request, token):
        membership = invitations.accept(request.user, token)
        return Response(MyMembershipSerializer(membership).data)
