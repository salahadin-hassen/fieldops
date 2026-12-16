# ADR-0003: Shared schema, URL-scoped tenancy, membership resolved per request

Status: accepted

## Context
A user can belong to several organizations. The active organization must never be trusted from
the client, yet the client has to say which organization it is working in.

## Decision
- Use a shared database and schema, with an `organization_id` column on every tenant-owned table.
- Tenant endpoints are nested under `/api/v1/orgs/{org_slug}/`. For each request the server
  resolves an **active Membership** for `(request.user, org_slug)`. If none exists, it returns
  `404 not_found`. The resolved membership supplies the organization *and* the role. Nothing is
  read from the request body or a header for this.
- Querysets start from the membership's organization. Foreign keys in bodies are validated
  against that same organization.

## Alternatives rejected
- **Active org in the session:** this is implicit state. Two browser tabs on different
  organizations would interfere, and URLs would not be shareable.
- **`X-Organization` header:** this works, but it is less visible in logs and links than a path segment.
- **Schema-per-tenant or database-per-tenant:** operationally heavy for this scale, and it complicates migrations.
- **Postgres row-level security:** a strong second layer, noted for Milestone 3. It needs a
  per-request `SET app.org_id` and careful pooling.

## Consequences
- Organization switching is just navigation.
- Isolation is tested systematically by sweeping every tenant route as a non-member.
