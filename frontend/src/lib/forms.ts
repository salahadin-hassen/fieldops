import type { FieldValues, Path, UseFormSetError } from "react-hook-form";
import { ApiError } from "../api/client";

/** Put server-side field errors onto the form fields; returns true if any were applied. */
export function applyServerErrors<T extends FieldValues>(error: unknown, setError: UseFormSetError<T>, fields: readonly string[]) {
  if (!(error instanceof ApiError)) return false;
  let applied = false;
  for (const [name, messages] of Object.entries(error.body.fields ?? {})) {
    if (fields.includes(name) && messages[0]) {
      setError(name as Path<T>, { type: "server", message: messages[0] });
      applied = true;
    }
  }
  return applied;
}
