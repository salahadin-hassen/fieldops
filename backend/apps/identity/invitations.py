"""Team invitations (Milestone 3).

Inviting someone gives the same response whether or not the email already has an account, so an
owner can no longer probe which addresses are registered. The plaintext token exists only in the
emailed link and, once, in the response to the owner who created it. The database keeps a hash.
"""

import hashlib
import secrets
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.audit.services import record
from apps.core.errors import AlreadyExists, BusinessRuleViolation, InvalidTransition

from .models import INVITATION_TTL_DAYS, Invitation, InvitationStatus, Membership, User

INVALID_LINK = "This invitation link is not valid. Ask the person who invited you to send a new one."


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _new_token() -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    return token, _hash(token)


def _notify(invitation: Invitation, token: str) -> None:
    from apps.notifications import services as notifications

    notifications.invitation_sent(invitation, token)


@transaction.atomic
def invite(actor: Membership, *, email: str, role: str) -> tuple[Invitation, str]:
    email = email.strip().lower()
    already_member = Membership.objects.filter(
        organization=actor.organization, user__email__iexact=email, is_active=True
    ).exists()
    if already_member:
        # Owners can already see who their members are, so this reveals nothing new.
        raise AlreadyExists("This person is already a member of the organization.")
    open_invite = (
        Invitation.objects.select_for_update()
        .filter(organization=actor.organization, email=email, accepted_at__isnull=True, revoked_at__isnull=True)
        .first()
    )
    if open_invite is not None:
        if open_invite.status == InvitationStatus.PENDING:
            raise AlreadyExists(
                "This email already has a pending invitation. Resend it instead.",
                extra={"existing_id": str(open_invite.pk)},
            )
        open_invite.revoked_at = timezone.now()  # expired: close it so a fresh one can be made
        open_invite.save(update_fields=["revoked_at"])
    token, token_hash = _new_token()
    invitation = Invitation.objects.create(
        organization=actor.organization,
        email=email,
        role=role,
        token_hash=token_hash,
        invited_by=actor,
        expires_at=timezone.now() + timedelta(days=INVITATION_TTL_DAYS),
    )
    record(actor, "invitation.sent", invitation, changes={"role": role})
    _notify(invitation, token)
    return invitation, token


def _lock_open(actor: Membership, invitation: Invitation) -> Invitation:
    invitation = Invitation.objects.select_for_update().get(pk=invitation.pk, organization=actor.organization)
    if invitation.accepted_at or invitation.revoked_at:
        raise InvalidTransition(f"This invitation was already {invitation.status}.")
    return invitation


@transaction.atomic
def resend(actor: Membership, invitation: Invitation) -> tuple[Invitation, str]:
    """New token and a fresh expiry; the old link stops working."""
    invitation = _lock_open(actor, invitation)
    if invitation.sent_count >= 5:
        raise BusinessRuleViolation("This invitation was sent 5 times. Revoke it and invite again if needed.")
    token, invitation.token_hash = _new_token()
    invitation.expires_at = timezone.now() + timedelta(days=INVITATION_TTL_DAYS)
    invitation.sent_count += 1
    invitation.save(update_fields=["token_hash", "expires_at", "sent_count"])
    record(actor, "invitation.resent", invitation, changes={"sent_count": invitation.sent_count})
    _notify(invitation, token)
    return invitation, token


@transaction.atomic
def revoke(actor: Membership, invitation: Invitation) -> Invitation:
    invitation = _lock_open(actor, invitation)
    invitation.revoked_at = timezone.now()
    invitation.save(update_fields=["revoked_at"])
    record(actor, "invitation.revoked", invitation)
    return invitation


def find(token: str) -> Invitation:
    """The invitation behind a link, if it can still be used. Every failure looks the same."""
    invitation = (
        Invitation.objects.select_related("organization", "invited_by__user").filter(token_hash=_hash(token)).first()
    )
    if invitation is None or invitation.status != InvitationStatus.PENDING:
        raise NotFound(INVALID_LINK)
    return invitation


@transaction.atomic
def accept(user: User, token: str) -> Membership:
    invitation = find(token)
    invitation = Invitation.objects.select_for_update().select_related("organization").get(pk=invitation.pk)
    if invitation.status != InvitationStatus.PENDING:  # lost a race with revoke/accept
        raise NotFound(INVALID_LINK)
    if user.email.lower() != invitation.email:
        raise BusinessRuleViolation(
            f"This invitation is for {invitation.email}. Sign in with that email to accept it.",
            code="invitation_email_mismatch",
        )
    membership = Membership.objects.select_for_update().filter(organization=invitation.organization, user=user).first()
    if membership is None:
        membership = Membership.objects.create(organization=invitation.organization, user=user, role=invitation.role)
    elif membership.is_active:
        raise AlreadyExists("You are already a member of this organization.")
    else:
        membership.is_active, membership.role = True, invitation.role
        membership.save(update_fields=["is_active", "role"])
    invitation.accepted_at = timezone.now()
    invitation.accepted_by = user
    invitation.save(update_fields=["accepted_at", "accepted_by"])
    record(
        membership,
        "membership.added",
        membership,
        label=user.full_name,
        changes={"role": invitation.role, "via": "invitation"},
    )
    return membership


@transaction.atomic
def sign_up_and_accept(*, token: str, password: str, full_name: str) -> tuple[User, Membership]:
    """Create an account for the invited email and join, in one step. The email comes from the
    invitation, never from the request, so the link proves ownership of that address."""
    invitation = find(token)
    if User.objects.filter(email__iexact=invitation.email).exists():
        raise BusinessRuleViolation(
            "An account with this email already exists. Sign in to accept the invitation.",
            code="account_exists",
        )
    user = User.objects.create_user(email=invitation.email, password=password, full_name=full_name.strip())
    return user, accept(user, token)
