import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { api } from "../api";
import { ApprovalCard } from "../ApprovalCard";
import { Empty, Loading, Problem } from "../ui";

export function ApprovalsPage() {
  const approvals = useQuery({ queryKey: ["approvals"], queryFn: () => api.approvals() });
  return (
    <>
      <h1>Approvals</h1>
      <p className="lead">Agents can draft emails, but nothing leaves until someone here approves it.</p>
      {approvals.isPending && <Loading what="approvals" />}
      <Problem error={approvals.error} retry={() => approvals.refetch()} />
      {approvals.data?.length === 0 && (
        <Empty title="Nothing to approve">When a check finds a problem, the drafted email appears here.</Empty>
      )}
      {approvals.data?.map((a) => (
        <section key={a.id}>
          <ApprovalCard approval={a} />
          <Link to={`/invoices/${a.trace_id}`}>See the invoice</Link>
        </section>
      ))}
    </>
  );
}
