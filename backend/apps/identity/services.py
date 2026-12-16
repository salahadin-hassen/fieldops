import secrets

from django.db import transaction
from django.utils.text import slugify

from apps.audit.services import record
from apps.core.errors import AlreadyExists, BusinessRuleViolation

from .models import Membership, Organization, Role, User

DEFAULT_CATEGORIES = ("Installation", "Repair", "Maintenance", "Inspection")


def _unique_slug(name: str) -> str:
    base = slugify(name)[:48] or "org"
    slug = base
    while Organization.objects.filter(slug=slug).exists():
        slug = f"{base}-{secrets.token_hex(3)}"
    return slug


@transaction.atomic
def create_organization(user: User, *, name: str, **fields) -> Membership:
    from apps.servicedesk.models import ServiceCategory

    organization = Organization.objects.create(name=name.strip(), slug=_unique_slug(name), **fields)
    membership = Membership.objects.create(organization=organization, user=user, role=Role.OWNER)
    ServiceCategory.objects.bulk_create(
        ServiceCategory(organization=organization, name=category) for category in DEFAULT_CATEGORIES
    )
    record(membership, "organization.created", organization, label=organization.name)
    return membership


@transaction.atomic
def sign_up(*, email: str, password: str, full_name: str, organization_name: str) -> tuple[User, Membership]:
    email = email.strip().lower()
    if User.objects.filter(email__iexact=email).exists():
        # Same wording as other validation errors; signup necessarily reveals that an email is taken.
        raise BusinessRuleViolation(
            "An account with this email already exists.", extra={"fields": {"email": ["Already registered."]}}
        )
    user = User.objects.create_user(email=email, password=password, full_name=full_name.strip())
    membership = create_organization(user, name=organization_name)
    return user, membership


@transaction.atomic
def add_member(actor: Membership, *, email: str, role: str) -> Membership:
    user = User.objects.filter(email__iexact=email.strip(), is_active=True).first()
    if user is None:
        raise BusinessRuleViolation(
            "No FieldOps account uses this email. Ask them to sign up first, then add them.",
            extra={"fields": {"email": ["No account with this email."]}},
        )
    existing = Membership.objects.select_for_update().filter(organization=actor.organization, user=user).first()
    if existing is not None:
        if existing.is_active:
            raise AlreadyExists("This person is already a member.", extra={"existing_id": str(existing.pk)})
        existing.is_active, existing.role = True, role
        existing.save(update_fields=["is_active", "role"])
        membership = existing
    else:
        membership = Membership.objects.create(organization=actor.organization, user=user, role=role)
    record(actor, "membership.added", membership, label=user.full_name, changes={"role": role})
    return membership


@transaction.atomic
def update_member(
    actor: Membership, membership: Membership, *, role: str | None = None, is_active: bool | None = None
) -> Membership:
    # Lock every owner row so two owners cannot demote each other at the same time.
    owners = list(
        Membership.objects.select_for_update().filter(organization=actor.organization, role=Role.OWNER, is_active=True)
    )
    membership = (
        Membership.objects.select_for_update()
        .select_related("user")
        .get(pk=membership.pk, organization=actor.organization)
    )
    new_role = role if role is not None else membership.role
    new_active = is_active if is_active is not None else membership.is_active
    loses_owner = membership.role == Role.OWNER and membership.is_active and (new_role != Role.OWNER or not new_active)
    if loses_owner and len(owners) <= 1:
        raise BusinessRuleViolation("An organization must keep at least one active owner.")
    if (membership.role == Role.TECHNICIAN and new_role != Role.TECHNICIAN) or not new_active:
        _ensure_no_open_assignments(membership)
    changes = {}
    if new_role != membership.role:
        changes["role"] = {"from": membership.role, "to": new_role}
    if new_active != membership.is_active:
        changes["is_active"] = new_active
    membership.role, membership.is_active = new_role, new_active
    membership.save(update_fields=["role", "is_active"])
    if changes:
        record(actor, "membership.updated", membership, label=membership.user.full_name, changes=changes)
    return membership


def _ensure_no_open_assignments(membership: Membership) -> None:
    from apps.workorders.models import ACTIVE_ASSIGNMENT_STATUSES, WorkOrderStatus

    open_jobs = membership.assigned_work_orders.filter(
        status__in=[*ACTIVE_ASSIGNMENT_STATUSES, WorkOrderStatus.AWAITING_REVIEW]
    ).count()
    if open_jobs:
        raise BusinessRuleViolation(f"This technician has {open_jobs} open job(s). Reassign them first.")
