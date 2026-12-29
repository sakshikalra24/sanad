import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api, type Approval } from "./api";
import { canDecide, useSession } from "./session";
import { Problem } from "./ui";

export function ApprovalCard({ approval }: { approval: Approval }) {
  const client = useQueryClient();
  const user = useSession();
  const decide = useMutation({
    mutationFn: (approve: boolean) => api.decideApproval(approval.id, approve),
    onSettled: () => {
      void client.invalidateQueries({ queryKey: ["approvals"] });
      void client.invalidateQueries({ queryKey: ["events"] });
    },
  });
  const { to, subject, body } = approval.arguments;
  return (
    <article className="letter">
      <dl>
        <dt>To</dt>
        <dd>{to}</dd>
        <dt>Subject</dt>
        <dd>{subject}</dd>
      </dl>
      <p className="body">{body}</p>
      {approval.warning && (
        <p className="warning">
          <strong>Read this one closely.</strong> {approval.warning}
        </p>
      )}
      {approval.status === "pending" ? (
        canDecide(user) ? (
          <div className="actions">
            <button type="button" disabled={decide.isPending} onClick={() => decide.mutate(true)}>
              Approve email
            </button>
            <button type="button" className="quiet" disabled={decide.isPending} onClick={() => decide.mutate(false)}>
              Reject
            </button>
          </div>
        ) : (
          <p className="note">Waiting for an owner or approver.</p>
        )
      ) : (
        <p className="note">
          {approval.status === "approved" ? "Approved and placed in the outbox" : "Rejected"} by {approval.decided_by}
        </p>
      )}
      <Problem error={decide.error} />
    </article>
  );
}
