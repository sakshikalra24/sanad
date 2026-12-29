import type { AgentEvent } from "./api";
import { time } from "./format";

const PURPOSE: Record<string, string> = {
  extract_invoice: "Read the invoice",
  match_terms: "Matched lines to clauses",
  plan_actions: "Drafted next steps",
  answer_question: "Answered a question",
  send_email: "send an email",
  issue_payment: "make a payment",
};

function describe(e: AgentEvent): string {
  const what = PURPOSE[e.name] ?? e.name;
  switch (e.kind) {
    case "model_call":
      return what;
    case "embedding":
      return `Indexed ${e.name}`;
    case "scan":
      return "Scanned the document";
    case "tool_call":
      return `Asked to ${what}`;
    case "approval":
      return `Request to ${what}`;
  }
}

const DECISION = { allowed: "Allowed", blocked: "Blocked", flagged: "Flagged", pending: "Held", failed: "Failed" };
const TONE = { allowed: "good", blocked: "bad", flagged: "bad", pending: "wait", failed: "bad" };

export function EventList({ events }: { events: AgentEvent[] }) {
  return (
    <div className="scroll">
      <table className="ledger">
        <thead>
          <tr>
            <th>Time</th>
            <th>Step</th>
            <th>Decision</th>
            <th>Why</th>
            <th>Model</th>
            <th className="num">Cost</th>
          </tr>
        </thead>
        <tbody>
          {events.map((e) => (
            <tr key={e.id}>
              <td className="nowrap">{time(e.created_at)}</td>
              <td>{describe(e)}</td>
              <td>
                <span className={`status ${TONE[e.decision]}`}>{DECISION[e.decision]}</span>
              </td>
              <td>{e.reason}</td>
              <td>{e.model}</td>
              <td className="num">{Number(e.cost_usd) > 0 && `$${Number(e.cost_usd).toFixed(4)}`}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
