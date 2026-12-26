import { useMutation } from "@tanstack/react-query";
import { type FormEvent, type ReactNode, useState } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { Logo } from "@/components/Layout";
import { Button, Failure, Field, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { User } from "@/lib/types";

type Session = { access_token: string; user: User };
const values = (e: FormEvent<HTMLFormElement>) => { e.preventDefault(); return Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>; };

const Shell = ({ title, children, footer }: { title: string; children: ReactNode; footer: ReactNode }) => (
  <div className="grid min-h-dvh place-items-center px-5 py-10">
    <div className="w-full max-w-sm"><Link to="/" className="mb-10 inline-block"><Logo /></Link><h1 className="mb-6 text-3xl">{title}</h1>{children}<div className="mt-6 text-soft">{footer}</div></div>
  </div>
);
const LinkTo = ({ to, children }: { to: string; children: ReactNode }) => <Link to={to} className="text-action underline-offset-4 hover:underline">{children}</Link>;
const Email = () => <Field label="E-mail">{(id) => <input id={id} name="email" type="email" required autoComplete="email" className="field" />}</Field>;
const Password = ({ fresh }: { fresh?: boolean }) => (
  <Field label={fresh ? "New password" : "Password"} hint={fresh ? "At least 10 characters. A short sentence works well." : undefined}>
    {(id) => <input id={id} name="password" type="password" required minLength={fresh ? 10 : undefined} autoComplete={fresh ? "new-password" : "current-password"} className="field" />}
  </Field>
);

function useSession(path: string) {
  const { signIn } = useAuth();
  return useMutation({ mutationFn: (body: Record<string, string>) => api.post<Session>(path, body), onSuccess: signIn });
}

export function Login() {
  const login = useSession("/auth/login");
  const { user } = useAuth();
  const from = (useLocation().state as { from?: string } | null)?.from;
  if (user) return <Navigate to={from ?? "/app"} replace />;
  return (
    <Shell title="Sign in" footer={<>New here? <LinkTo to="/register">Create an account</LinkTo></>}>
      <form onSubmit={(e) => login.mutate(values(e))} className="space-y-4">
        <Email /><Password /><Failure error={login.error} />
        <Button type="submit" variant="primary" busy={login.isPending} className="w-full py-2.5">Sign in</Button>
        <LinkTo to="/forgot-password">Forgot your password?</LinkTo>
      </form>
    </Shell>
  );
}

export function Register() {
  const register = useSession("/auth/register");
  const { user } = useAuth();
  if (user) return <Navigate to="/app" replace />;
  return (
    <Shell title="Create your library" footer={<>Already have an account? <LinkTo to="/login">Sign in</LinkTo></>}>
      <form onSubmit={(e) => register.mutate(values(e))} className="space-y-4">
        <Field label="Name">{(id) => <input id={id} name="name" required maxLength={120} autoComplete="name" className="field" />}</Field>
        <Email /><Password fresh /><Failure error={register.error} />
        <Button type="submit" variant="primary" busy={register.isPending} className="w-full py-2.5">Create account</Button>
      </form>
    </Shell>
  );
}

export function Forgot() {
  const ask = useMutation({ mutationFn: (body: object) => api.post<{ detail: string }>("/auth/password/forgot", body) });
  return (
    <Shell title="Reset your password" footer={<LinkTo to="/login">Back to sign in</LinkTo>}>
      {ask.data ? <p role="status">{ask.data.detail} It works for 30 minutes.</p> : (
        <form onSubmit={(e) => ask.mutate(values(e))} className="space-y-4"><Email /><Failure error={ask.error} />
          <Button type="submit" variant="primary" busy={ask.isPending} className="w-full py-2.5">Send reset link</Button></form>)}
    </Shell>
  );
}

export function Reset() {
  // The token travels after '#', so it never reaches server logs or Referer headers.
  const [token] = useState(() => new URLSearchParams(location.hash.slice(1)).get("token") ?? "");
  const navigate = useNavigate();
  const toast = useToast();
  const reset = useMutation({
    mutationFn: (body: Record<string, string>) => api.post<void>("/auth/password/reset", { ...body, token }),
    onSuccess: () => { toast("Password changed. Sign in with the new one."); navigate("/login"); },
  });
  return (
    <Shell title="Choose a new password" footer={<LinkTo to="/forgot-password">Ask for a new link</LinkTo>}>
      {token ? <form onSubmit={(e) => reset.mutate(values(e))} className="space-y-4"><Password fresh /><Failure error={reset.error} />
        <Button type="submit" variant="primary" busy={reset.isPending} className="w-full py-2.5">Change password</Button></form>
        : <p>This link is incomplete. Open it from the e-mail again, or ask for a new one.</p>}
    </Shell>
  );
}
