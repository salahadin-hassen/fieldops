# ADR-0010: People join an organization through emailed invitations

Status: accepted (Milestone 3). Replaces `POST /orgs/{slug}/members/`.

## Context
Before this, an owner added a member by typing the email of an *existing* FieldOps account. That
had two problems. The person had to sign up first, which created a stray organization of their
own. And the endpoint answered differently for registered and unregistered emails, so an owner
could probe which addresses had accounts.

## Decision
- An owner creates an invitation for `(email, role)`. The response is the same whether or not
  the email is registered. At most one open invitation exists per organization and email
  (partial unique index). An expired one is closed automatically when the email is invited again.
- The token is 32 random bytes (`secrets.token_urlsafe`). Only its SHA-256 hash is stored. The
  plaintext appears in the invitation email and once in the owner's create or resend response,
  so the owner can share the link directly while no email provider is configured. The stored
  copy of the email loses the link as soon as it is sent.
- A link expires after 7 days and works once. Resending rotates the token and resets the expiry,
  up to 5 sends. Revoking kills the link.
- **Accepting needs the token *and* the invited email.** A signed-in user accepts only if their
  account email matches. A new person signs up through the link: the account email is taken from
  the invitation, never from the request body, so possession of the link is the proof of email
  ownership. An existing account must sign in rather than sign up.
- Accepting a former member's invitation reactivates their membership with the invited role.
- The public link endpoints (`GET /invitations/{token}/`, `POST …/accept/`) share the
  `invitation` throttle (20/min). Creating and resending share `invitation_send` (30/hour per
  owner), so FieldOps can't be used as a mail relay. Every unusable link (unknown, used, revoked,
  expired) gets the same 404 message.

## Consequences
- The link preview tells its holder whether the invited email already has an account, so the
  page can show "sign in" or "create account". Only someone holding a valid link learns this.
- `services.add_member` is gone. Seed data and tests create memberships directly.
- A dead-lettered invitation email keeps its link in the database until the invitation expires
  or is revoked.
