import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useNavigate } from "react-router";
import { z } from "zod";
import { post } from "../api/client";
import type { Me } from "../api/types";
import { Button } from "../components/ui/Button";
import { TextField } from "../components/ui/Field";
import { MutationError } from "../components/ui/States";
import { meKey } from "../features/session";
import { applyServerErrors } from "../lib/forms";
import { AuthFrame } from "./Login";

const schema = z.object({
  full_name: z.string().trim().min(1, "Enter your name."),
  organization_name: z.string().trim().min(1, "Enter your business name."),
  email: z.string().trim().email("Enter a valid email address."),
  password: z.string().min(10, "Use at least 10 characters."),
});
type Values = z.infer<typeof schema>;
const FIELDS = ["full_name", "organization_name", "email", "password"] as const;

export function SignupPage() {
  const navigate = useNavigate();
  const client = useQueryClient();
  const { register, handleSubmit, formState, setError } = useForm<Values>({ resolver: zodResolver(schema) });
  const [formError, setFormError] = useState<unknown>(null);
  const signup = useMutation({
    mutationFn: (values: Values) => post<Me>("auth/signup/", values),
    onSuccess: (me) => {
      client.setQueryData(meKey, me);
      navigate("/");
    },
    onMutate: () => setFormError(null),
    onError: (error) => {
      if (!applyServerErrors(error, setError, FIELDS)) setFormError(error);
    },
  });
  const e = formState.errors;
  return (
    <AuthFrame
      title="Create your business account"
      footer={
        <>
          Already have an account? <Link to="/login" className="font-semibold text-white underline">Sign in</Link>
        </>
      }
    >
      <form noValidate className="flex flex-col gap-4" onSubmit={handleSubmit((v) => signup.mutate(v))}>
        <TextField label="Your name" autoComplete="name" error={e.full_name?.message} {...register("full_name")} />
        <TextField label="Business name" autoComplete="organization" error={e.organization_name?.message} {...register("organization_name")} />
        <TextField label="Work email" type="email" autoComplete="email" error={e.email?.message} {...register("email")} />
        <TextField
          label="Password"
          type="password"
          autoComplete="new-password"
          hint="At least 10 characters. Avoid common passwords."
          error={e.password?.message}
          {...register("password")}
        />
        <MutationError error={formError} />
        <Button type="submit" variant="primary" busy={signup.isPending}>
          Create account
        </Button>
      </form>
    </AuthFrame>
  );
}
