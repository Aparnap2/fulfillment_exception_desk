import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { ShieldCheck } from "lucide-react";
import { postJson } from "../../lib/apiClient";

export interface AuthProfile {
  user_id: string;
  email: string;
  full_name: string;
  tenant_id: string;
  tenant_slug: string;
  role: string;
  can_approve_resolutions: boolean;
  csrf_token: string;
}

export function LoginPage({
  onSuccess,
  sessionExpired,
}: {
  onSuccess: (profile: AuthProfile) => void;
  sessionExpired: boolean;
}) {
  const [email, setEmail] = useState("ops.manager@brand.example");
  const [password, setPassword] = useState("DemoPassword123!");

  const loginMut = useMutation({
    mutationFn: () => postJson<AuthProfile>("/api/v1/auth/login", { email, password }),
    onSuccess,
  });

  return (
    <div className="min-h-screen flex items-center justify-center bg-slate-100 px-4">
      <div className="w-full max-w-md bg-white rounded-xl border border-slate-200 shadow-sm p-6 space-y-5">
        <div className="flex items-center gap-2.5">
          <div className="p-2 rounded-lg bg-slate-900 text-white">
            <ShieldCheck className="w-5 h-5" />
          </div>
          <div>
            <h1 className="text-lg font-semibold text-slate-900">Fulfillment Exception Desk</h1>
            <p className="text-xs text-slate-500">Sign in to your tenant workspace</p>
          </div>
        </div>

        {sessionExpired && (
          <div className="rounded-md bg-amber-50 border border-amber-200 px-3 py-2 text-xs text-amber-900">
            Your session expired. Please sign in again.
          </div>
        )}

        {loginMut.isError && (
          <div className="rounded-md bg-rose-50 border border-rose-200 px-3 py-2 text-xs text-rose-800">
            {loginMut.error instanceof Error ? loginMut.error.message : "Login failed"}
          </div>
        )}

        <form
          onSubmit={(e) => {
            e.preventDefault();
            loginMut.mutate();
          }}
          className="space-y-4"
        >
          <div>
            <label htmlFor="login-email" className="block text-xs font-medium text-slate-700 mb-1">
              Operator Email
            </label>
            <input
              id="login-email"
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label htmlFor="login-password" className="block text-xs font-medium text-slate-700 mb-1">
              Password
            </label>
            <input
              id="login-password"
              type="password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <button
            type="submit"
            disabled={loginMut.isPending}
            className="w-full py-2 rounded-md bg-slate-900 text-white text-sm font-medium hover:bg-slate-800 disabled:opacity-50"
          >
            {loginMut.isPending ? "Signing in..." : "Sign In"}
          </button>
        </form>

        <div className="text-xs text-slate-500 border-t border-slate-100 pt-3">
          Demo Admin: <span className="font-mono">ops.manager@brand.example</span>
          <br />
          Demo Operator: <span className="font-mono">ops.associate@brand.example</span>
        </div>
      </div>
    </div>
  );
}
