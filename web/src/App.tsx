import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { NavLink, Navigate, Route, Routes } from "react-router";
import { api, ApiError } from "./api";
import { ActivityPage } from "./pages/Activity";
import { ApprovalsPage } from "./pages/Approvals";
import { ContractPage } from "./pages/Contract";
import { ContractsPage } from "./pages/Contracts";
import { InvoicePage } from "./pages/Invoice";
import { InvoicesPage } from "./pages/Invoices";
import { SignInPage } from "./pages/SignIn";
import { SessionContext } from "./session";
import { Empty, Loading, Problem } from "./ui";

export function App() {
  const client = useQueryClient();
  const me = useQuery({ queryKey: ["me"], queryFn: api.me, staleTime: 5 * 60_000 });
  const approvals = useQuery({
    queryKey: ["approvals"],
    queryFn: () => api.approvals(),
    enabled: me.isSuccess,
    refetchInterval: 15_000,
  });
  const signOut = useMutation({ mutationFn: api.logout, onSuccess: () => client.resetQueries() });

  if (me.isPending) return <Loading what="your workspace" />;
  if (me.error instanceof ApiError && me.error.status === 401) return <SignInPage />;
  if (me.error) return <Problem error={me.error} retry={() => me.refetch()} />;

  const waiting = approvals.data?.filter((a) => a.status === "pending").length ?? 0;
  return (
    <SessionContext value={me.data}>
      <a className="skip" href="#content">
        Skip to content
      </a>
      <header className="top">
        <NavLink to="/invoices" className="brand">
          Sanad <span lang="ar">سند</span>
        </NavLink>
        <nav aria-label="Main">
          <NavLink to="/invoices">Invoices</NavLink>
          <NavLink to="/contracts">Contracts</NavLink>
          <NavLink to="/approvals">
            Approvals {waiting > 0 && <span className="count" aria-label={`${waiting} waiting`}>{waiting}</span>}
          </NavLink>
          <NavLink to="/activity">Agent activity</NavLink>
        </nav>
        <div className="account">
          <span>{me.data.company}</span>
          <button type="button" className="quiet" onClick={() => signOut.mutate()}>
            Sign out
          </button>
        </div>
      </header>
      <main id="content">
        <Routes>
          <Route path="/" element={<Navigate to="/invoices" replace />} />
          <Route path="/invoices" element={<InvoicesPage />} />
          <Route path="/invoices/:id" element={<InvoicePage />} />
          <Route path="/contracts" element={<ContractsPage />} />
          <Route path="/contracts/:id" element={<ContractPage />} />
          <Route path="/approvals" element={<ApprovalsPage />} />
          <Route path="/activity" element={<ActivityPage />} />
          <Route path="*" element={<Empty title="Page not found">Choose a section above to carry on.</Empty>} />
        </Routes>
      </main>
    </SessionContext>
  );
}
