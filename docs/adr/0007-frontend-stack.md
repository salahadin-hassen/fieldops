# ADR-0007: Frontend stack

Status: accepted

React 19, TypeScript (strict), Vite, React Router, TanStack Query for all server state,
react-hook-form + zod for forms, Tailwind CSS v4 for styling, and a small in-repo component set
(`src/components/ui`). No global state library: server state lives in the Query cache, and the
active organization comes from the URL.

The UI derives *what it may show* from server responses (`membership.role` and
`work_order.allowed_actions`). It never decides *what is allowed*. The server rejects anything
the UI gets wrong.
