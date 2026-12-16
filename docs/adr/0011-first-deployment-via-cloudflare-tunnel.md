# ADR-0011: First deployment runs on the author's machine behind Cloudflare

Status: accepted (Milestone 4). Temporary: superseded once a VM is approved.

## Context
The intended production setup is one VM running Docker Compose with Caddy for TLS
(`docker-compose.tls.yml`, docs/deployment.md). No VM was available, and paid infrastructure needs
the owner's approval. The owner's domain, sahelyon.com, is on Cloudflare. The credentials on the
authoring machine (Wrangler's sign-in) may create tunnels, Workers VPC services and Worker custom
domains, but not DNS records. That rules out the usual "tunnel + CNAME" setup without another
browser login.

## Decision
- Serve `fieldops.sahelyon.com` with a Worker on a custom domain. Cloudflare creates the DNS record
  for a custom domain itself. The Worker forwards every request through a Workers VPC service to a
  remotely-managed Cloudflare Tunnel, and from there to Caddy on `127.0.0.1:8180` on the authoring
  machine. Cost: $0. The Worker runs on the Workers Free plan, and Workers VPC is free during its beta.
- The Worker stays minimal. It redirects HTTP to HTTPS, replaces client-sent `X-Forwarded-*`
  headers with Cloudflare's view of the client, and returns 503 when the origin is unreachable.
  Security headers, caching and routing stay at the origin (Caddy), in the same shape as the nginx
  config, so the same verifier checks both.
- The app runs with production settings as systemd user services. Secrets live outside the
  repository (`~/.config/fieldops/*.env`, mode 600). The database is `fieldops_live` in the existing
  PostgreSQL 16 cluster. There is a nightly backup.

## Consequences
- The site is up only while the authoring machine is on and online.
- There is no Redis and no Celery worker. Tasks run inline after commit, and the cache is
  per-process, so gunicorn runs one process with threads.
- Workers VPC is a beta. If its pricing or API changes, move to a VM using the Compose path,
  which needs no code changes.
- The Docker images and the VM path are still unexercised. CI is meant to cover them.
