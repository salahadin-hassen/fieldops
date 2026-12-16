import type { ReactNode } from "react";
import { ApiError } from "../../api/client";

export function Loading({ label = "Loading" }: { label?: string }) {
  return (
    <div role="status" className="flex items-center gap-3 py-10 text-steel">
      <span className="size-4 animate-spin rounded-full border-2 border-rule border-t-ink" aria-hidden />
      {label}…
    </div>
  );
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const message =
    error instanceof ApiError
      ? error.status === 404
        ? "This record doesn't exist, or you don't have access to it."
        : error.message
      : "Something went wrong while loading this page.";
  return (
    <div role="alert" className="rounded-md border border-st-stopped/40 bg-st-stopped/5 px-4 py-3 text-ink">
      <p>{message}</p>
      {onRetry && (
        <button type="button" onClick={onRetry} className="mt-2 text-sm font-semibold underline">
          Try again
        </button>
      )}
    </div>
  );
}

export function EmptyState({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="rounded-md border border-dashed border-rule px-6 py-10 text-center">
      <p className="font-display text-xl font-semibold">{title}</p>
      {children && <div className="mx-auto mt-1 max-w-md text-steel">{children}</div>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

/** Inline error for a failed mutation: the server's message, plus any non-field detail. */
export function MutationError({ error }: { error: unknown }) {
  if (!error) return null;
  const message = error instanceof ApiError ? error.message : "The change could not be saved.";
  return (
    <p role="alert" className="rounded-md bg-st-stopped/8 px-3 py-2 text-sm text-st-stopped">
      {message}
    </p>
  );
}
