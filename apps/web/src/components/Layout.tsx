import { ReactNode } from "react";
import { NavLink } from "react-router-dom";
import { Bot, ShieldCheck, AlertCircle, Upload, Plug, LogOut, Wrench } from "lucide-react";
import type { AuthProfile } from "../features/auth/LoginPage";

const navItems = [
  { to: "/", label: "Command Center", icon: Bot, end: true },
  { to: "/approvals", label: "Approval Center", icon: ShieldCheck, end: false },
  { to: "/cases", label: "Exceptions", icon: AlertCircle, end: false },
  { to: "/imports", label: "CSV Imports", icon: Upload, end: false },
  { to: "/integrations", label: "Integrations", icon: Plug, end: false },
];

export function Layout({
  children,
  user,
  onLogout,
}: {
  children: ReactNode;
  user?: AuthProfile | null;
  onLogout?: () => void;
}) {
  return (
    <div className="min-h-screen flex bg-slate-50 text-slate-900">
      <aside className="w-60 bg-slate-900 text-slate-100 flex flex-col shrink-0">
        <div className="px-5 py-5 border-b border-slate-800">
          <div className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            {user?.tenant_slug || "Operations Desk"}
          </div>
          <div className="text-base font-semibold text-white mt-0.5">
            Fulfillment Exception
          </div>
        </div>
        <nav className="flex-1 px-3 py-4 space-y-1" aria-label="Primary Navigation">
          {[
            ...navItems,
            ...(user?.role === "admin"
              ? [{ to: "/diagnostics", label: "Diagnostics", icon: Wrench, end: false }]
              : []),
          ].map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  `flex items-center gap-2.5 px-3 py-2 rounded-md text-sm font-medium transition-colors ${
                    isActive
                      ? "bg-slate-800 text-white"
                      : "text-slate-300 hover:bg-slate-800/60 hover:text-white"
                  }`
                }
              >
                <Icon className="w-4 h-4 shrink-0" />
                <span>{item.label}</span>
              </NavLink>
            );
          })}
        </nav>
        <div className="px-4 py-3 border-t border-slate-800 text-xs text-slate-300 space-y-2">
          <div>
            <div className="font-medium truncate">{user?.email || "ops.manager@brand.example"}</div>
            <div className="text-slate-400 capitalize">Role: {user?.role || "operator"}</div>
          </div>
          {onLogout && (
            <button
              type="button"
              onClick={onLogout}
              className="inline-flex items-center gap-1.5 text-xs text-slate-300 hover:text-white"
            >
              <LogOut className="w-3.5 h-3.5" /> Sign out
            </button>
          )}
        </div>
      </aside>
      <main className="flex-1 min-w-0">
        <div className="max-w-7xl mx-auto px-6 py-6">{children}</div>
      </main>
    </div>
  );
}
