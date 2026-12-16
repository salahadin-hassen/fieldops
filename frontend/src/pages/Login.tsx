import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router";
import { z } from "zod";
import { Button } from "../components/ui/Button";
import { TextField } from "../components/ui/Field";
import { MutationError } from "../components/ui/States";
import { useLogin, useMe } from "../features/session";
import { safeNext } from "../lib/redirect";

const schema = z.object({
  email: z.string().trim().min(1, "Enter your email.").email("Enter a valid email address."),
  password: z.string().min(1, "Enter your password."),
});
type Values = z.infer<typeof schema>;

export function AuthFrame({ title, children, footer }: { title: string; children: React.ReactNode; footer: React.ReactNode }) {
  return (
    <div className="grid min-h-dvh place-items-center bg-ink px-4 py-10">
      <div className="w-full max-w-[400px]">
        <div className="mb-6 flex items-center gap-2 text-white">
          <span aria-hidden className="grid size-8 place-items-center rounded bg-hivis font-display text-xl font-bold text-ink">F</span>
          <span className="font-display text-2xl font-semibold tracking-wide">FieldOps</span>
        </div>
        <div className="rounded-lg bg-sheet p-7">
          <h1 className="mb-5 font-display text-3xl font-semibold">{title}</h1>
          {children}
        </div>
        <p className="mt-4 text-center text-sm text-white/75">{footer}</p>
      </div>
    </div>
  );
}

export function LoginPage() {
  const me = useMe();
  const login = useLogin();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const next = safeNext(params.get("next"));
  const { register, handleSubmit, formState } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { email: params.get("email") ?? "", password: "" },
  });

  if (me.data) return <Navigate to={next} replace />;

  return (
    <AuthFrame
      title="Sign in"
      footer={
        <>
          New to FieldOps? <Link to="/signup" className="font-semibold text-white underline">Create your business account</Link>
        </>
      }
    >
      <form
        noValidate
        className="flex flex-col gap-4"
        onSubmit={handleSubmit((values) => login.mutate(values, { onSuccess: () => navigate(next) }))}
      >
        <TextField label="Email" type="email" autoComplete="username" error={formState.errors.email?.message} {...register("email")} />
        <TextField
          label="Password"
          type="password"
          autoComplete="current-password"
          error={formState.errors.password?.message}
          {...register("password")}
        />
        <MutationError error={login.error} />
        <Button type="submit" variant="primary" busy={login.isPending}>
          Sign in
        </Button>
      </form>
    </AuthFrame>
  );
}
