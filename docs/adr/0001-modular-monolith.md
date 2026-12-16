# ADR-0001: Modular monolith on Django + DRF

Status: accepted (2026-12-14)

## Context
FieldOps has a small team, one database and highly relational, transactional workflows. A work
order transition touches the work order, its history, the assignment history and the audit log,
and all of that must commit atomically.

## Decision
Build one Django project with domain apps (`identity`, `customers`, `servicedesk`, `workorders`,
`audit`, plus `core`). Business operations live in each app's `services.py`. Apps may import
each other's models and services, but not each other's views or serializers.

## Consequences
- Cross-domain operations get ACID transactions for free. There are no distributed sagas.
- Module boundaries are a convention, enforced in code review. If a domain ever needs to be
  extracted, its `services.py` is the seam.
- We do not use microservices, Kubernetes or event streaming until a measured need appears.
