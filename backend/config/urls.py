from django.conf import settings
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework.routers import SimpleRouter

from apps.audit.views import AuditEventViewSet
from apps.billing.views import InvoiceViewSet
from apps.core.views import healthz, readyz
from apps.customers.views import CustomerViewSet
from apps.identity import views as identity
from apps.notifications.views import NotificationViewSet
from apps.servicedesk.views import EstimateViewSet, ServiceCategoryViewSet, ServiceRequestViewSet
from apps.workorders.views import OverviewView, ScheduleView, TimeOffViewSet, WorkOrderViewSet

# Every route registered here is tenant-scoped: its view must use OrgScopedMixin
# (enforced by apps/core/tests/test_tenant_isolation.py).
tenant = SimpleRouter()
tenant.register("members", identity.MemberViewSet, basename="member")
tenant.register("invitations", identity.InvitationViewSet, basename="invitation")
tenant.register("customers", CustomerViewSet, basename="customer")
tenant.register("service-categories", ServiceCategoryViewSet, basename="service-category")
tenant.register("service-requests", ServiceRequestViewSet, basename="service-request")
tenant.register("estimates", EstimateViewSet, basename="estimate")
tenant.register("work-orders", WorkOrderViewSet, basename="work-order")
tenant.register("time-off", TimeOffViewSet, basename="time-off")
tenant.register("invoices", InvoiceViewSet, basename="invoice")
tenant.register("notifications", NotificationViewSet, basename="notification")
tenant.register("audit-events", AuditEventViewSet, basename="audit-event")

api_v1 = [
    path("auth/csrf/", identity.CsrfView.as_view(), name="auth-csrf"),
    path("auth/login/", identity.LoginView.as_view(), name="auth-login"),
    path("auth/logout/", identity.LogoutView.as_view(), name="auth-logout"),
    path("auth/signup/", identity.SignUpView.as_view(), name="auth-signup"),
    path("auth/me/", identity.MeView.as_view(), name="auth-me"),
    path("invitations/<str:token>/", identity.InvitationLinkView.as_view(), name="invitation-link"),
    path("invitations/<str:token>/accept/", identity.InvitationAcceptView.as_view(), name="invitation-accept"),
    path("orgs/", identity.OrganizationListView.as_view(), name="org-list"),
    path("orgs/<slug:org_slug>/", identity.OrganizationDetailView.as_view(), name="org-detail"),
    path("orgs/<slug:org_slug>/overview/", OverviewView.as_view(), name="org-overview"),
    path("orgs/<slug:org_slug>/schedule/", ScheduleView.as_view(), name="org-schedule"),
    path("orgs/<slug:org_slug>/", include(tenant.urls)),
]

urlpatterns = [
    path("healthz", healthz),
    path("readyz", readyz),
    path("api/v1/", include(api_v1)),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="api-docs"),
]
# Django admin is for platform operators (is_staff), not tenants; the path is configurable so it
# is not at a guessable URL in production.
urlpatterns.append(path(settings.ADMIN_URL, admin.site.urls))
