import { forwardRef, useId, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from "react";

const control =
  "w-full rounded-md border border-rule bg-sheet px-3 py-2 text-[15px] text-ink placeholder:text-steel/70 " +
  "focus:border-ink focus:outline-none aria-[invalid=true]:border-st-stopped";

interface FieldShell {
  label: string;
  error?: string;
  hint?: ReactNode;
}

function Shell({ id, label, error, hint, children }: FieldShell & { id: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-sm font-medium text-ink">
        {label}
      </label>
      {children}
      {error ? (
        <p id={`${id}-error`} className="text-sm text-st-stopped">
          {error}
        </p>
      ) : hint ? (
        <p className="text-sm text-steel">{hint}</p>
      ) : null}
    </div>
  );
}

export const TextField = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement> & FieldShell>(
  function TextField({ label, error, hint, id, ...props }, ref) {
    const auto = useId();
    const fieldId = id ?? auto;
    return (
      <Shell id={fieldId} label={label} error={error} hint={hint}>
        <input
          ref={ref}
          id={fieldId}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? `${fieldId}-error` : undefined}
          className={control}
          {...props}
        />
      </Shell>
    );
  },
);

export const TextArea = forwardRef<HTMLTextAreaElement, TextareaHTMLAttributes<HTMLTextAreaElement> & FieldShell>(
  function TextArea({ label, error, hint, id, rows = 3, ...props }, ref) {
    const auto = useId();
    const fieldId = id ?? auto;
    return (
      <Shell id={fieldId} label={label} error={error} hint={hint}>
        <textarea
          ref={ref}
          id={fieldId}
          rows={rows}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? `${fieldId}-error` : undefined}
          className={control}
          {...props}
        />
      </Shell>
    );
  },
);

export const SelectField = forwardRef<HTMLSelectElement, SelectHTMLAttributes<HTMLSelectElement> & FieldShell>(
  function SelectField({ label, error, hint, id, children, ...props }, ref) {
    const auto = useId();
    const fieldId = id ?? auto;
    return (
      <Shell id={fieldId} label={label} error={error} hint={hint}>
        <select
          ref={ref}
          id={fieldId}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? `${fieldId}-error` : undefined}
          className={control}
          {...props}
        >
          {children}
        </select>
      </Shell>
    );
  },
);
