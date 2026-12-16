import { Link, type LinkProps } from "react-router";
import type { ButtonHTMLAttributes } from "react";

type Variant = "primary" | "secondary" | "ghost" | "danger";

const styles: Record<Variant, string> = {
  // Hi-vis amber is reserved for the main action on a screen.
  primary: "bg-hivis text-ink hover:bg-[#ffc81f] active:bg-hivis-deep border-hivis-deep/40",
  secondary: "bg-sheet text-ink border-rule hover:border-steel",
  ghost: "bg-transparent text-ink border-transparent hover:bg-ink/5",
  danger: "bg-sheet text-st-stopped border-st-stopped/40 hover:bg-st-stopped hover:text-white",
};

export function Button({
  variant = "secondary",
  busy = false,
  className = "",
  children,
  disabled,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; busy?: boolean }) {
  return (
    <button
      type="button"
      {...props}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      className={`inline-flex items-center justify-center gap-2 rounded-md border px-3.5 py-2 text-sm font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-55 ${styles[variant]} ${className}`}
    >
      {busy && <span className="size-3.5 animate-spin rounded-full border-2 border-current border-t-transparent" aria-hidden />}
      {children}
    </button>
  );
}

export function ButtonLink({ variant = "secondary", className = "", ...props }: LinkProps & { variant?: Variant }) {
  return (
    <Link
      {...props}
      className={`inline-flex items-center justify-center gap-2 rounded-md border px-3.5 py-2 text-sm font-semibold transition-colors ${styles[variant]} ${className}`}
    />
  );
}
