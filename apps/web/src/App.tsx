import { useEffect, useState } from "react";
import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { DiagnosticsPage } from "./features/admin/DiagnosticsPage";
import { AgentCommandCenterPage } from "./features/agent/AgentCommandCenterPage";
import { ApprovalCenterPage } from "./features/approvals/ApprovalCenterPage";
import { DashboardPage } from "./features/dashboard/DashboardPage";
import { CasesListPage } from "./features/cases/CasesListPage";
import { CaseDetailPage } from "./features/cases/CaseDetailPage";
import { ImportsPage } from "./features/imports/ImportsPage";
import { IntegrationsPage } from "./features/integrations/IntegrationsPage";
import { AuthProfile, LoginPage } from "./features/auth/LoginPage";
import { getJson, postJson } from "./lib/apiClient";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 10_000,
      retry: 1,
    },
  },
});

function AuthenticatedShell() {
  const [sessionExpired, setSessionExpired] = useState(false);

  const {
    data: user,
    isLoading,
    refetch,
  } = useQuery({
    queryKey: ["auth-me"],
    queryFn: () => getJson<AuthProfile>("/api/v1/auth/me"),
    retry: false,
  });

  useEffect(() => {
    const handler = () => {
      setSessionExpired(true);
      queryClient.setQueryData(["auth-me"], null);
    };
    window.addEventListener("fed:session-expired", handler);
    return () => window.removeEventListener("fed:session-expired", handler);
  }, []);

  if (isLoading) {
    return (
      <div className="min-h-screen flex items-center justify-center text-sm text-slate-500">
        Verifying session...
      </div>
    );
  }

  if (!user) {
    return (
      <LoginPage
        sessionExpired={sessionExpired}
        onSuccess={(profile) => {
          setSessionExpired(false);
          queryClient.setQueryData(["auth-me"], profile);
          void refetch();
        }}
      />
    );
  }

  const handleLogout = async () => {
    try {
      await postJson("/api/v1/auth/logout", {});
    } finally {
      queryClient.clear();
      queryClient.setQueryData(["auth-me"], null);
    }
  };

  return (
    <Layout user={user} onLogout={() => void handleLogout()}>
      <Routes>
        <Route path="/" element={<AgentCommandCenterPage />} />
        <Route path="/dashboard" element={<DashboardPage />} />
        <Route path="/approvals" element={<ApprovalCenterPage />} />
        <Route path="/cases" element={<CasesListPage />} />
        <Route path="/cases/:caseId" element={<CaseDetailPage />} />
        <Route path="/imports" element={<ImportsPage />} />
        <Route path="/integrations" element={<IntegrationsPage />} />
        <Route path="/diagnostics" element={<DiagnosticsPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Layout>
  );
}

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <AuthenticatedShell />
      </BrowserRouter>
    </QueryClientProvider>
  );
}
