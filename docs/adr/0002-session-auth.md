# ADR-0002: Cookie sessions with CSRF rather than JWT

Status: accepted

## Context
The only API client is our own SPA, served from the same origin.

## Decision
Use Django session authentication with an `HttpOnly` session cookie and Django's CSRF
protection. The SPA fetches `/api/v1/auth/csrf/` once, then sends the `csrftoken` cookie value
as `X-CSRFToken` on unsafe requests. The SPA and API share an origin (through the Vite proxy in
development and nginx in production), so there is no CORS configuration at all.

## Alternatives rejected
- **JWT in localStorage:** readable by any XSS payload, and revocation is hard.
- **JWT in a cookie:** has the same CSRF requirements as sessions, with none of the server-side
  revocation.

## Consequences
- Logout and deactivation take effect immediately, because sessions live on the server.
- A future mobile app or third-party API will need token auth. We would add it as a second
  DRF authentication class, scoped to those clients.
