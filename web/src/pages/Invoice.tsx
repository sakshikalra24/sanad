import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router";
import { api, type Finding, type InvoiceDetail } from "../api";
import { ApprovalCard } from "../ApprovalCard";
import { EventList } from "../EventList";
import { day, figure, money, quantity } from "../format";
import { canDecide, useSession } from "../session";
import { Loading, Problem, Quoted, Status } from "../ui";

function Sheet({ invoice, selected }: { invoice: InvoiceDetail; selected: Finding | undefined }) {
  const problems = invoice.findings.filter((f) => f.status !== "dismissed");
  const at = (position: number, kind: string) => problems.some((f) => f.line_position === position && f.kind === kind);
  const about = (kind: string) => (problems.some((f) => f.kind === kind) ? "num red" : "num");
  return (
    <div className="scroll">
      <table className="ledger sheet">
        <caption>What the supplier billed, in {invoice.currency}</caption>
        <thead>
          <tr>
            <th>Description</th>
            <th className="num">Quantity</th>
            <th className="num">Unit price</th>
            <th className="num">Amount</th>
          </tr>
        </thead>
        <tbody>
          {invoice.lines.map((line) => (
            <tr key={line.position} className={selected?.line_position === line.position ? "selected" : undefined}>
              <td className={at(line.position, "not_in_contract") ? "red" : undefined}>{line.description}</td>
              <td className="num">{quantity(line.quantity)}</td>
              <td className="num">
                {at(line.position, "overcharge") && line.agreed_rate ? (
                  <span className="wrong">
                    <s aria-label={`billed ${figure(line.unit_price)}`}>{figure(line.unit_price)}</s>
                    <b aria-label={`agreed ${figure(line.agreed_rate)}`}>{figure(line.agreed_rate)}</b>
                  </span>
                ) : (
                  figure(line.unit_price)
                )}
              </td>
              <td className={at(line.position, "line_total") ? "num red" : "num"}>{figure(line.amount)}</td>
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr>
            <th colSpan={3}>Subtotal</th>
            <td className={about("subtotal")}>{figure(invoice.subtotal ?? "0")}</td>
          </tr>
          <tr>
            <th colSpan={3}>VAT</th>
            <td className={about("vat")}>{figure(invoice.vat ?? "0")}</td>
          </tr>
          <tr className="grand">
            <th colSpan={3}>Total</th>
            <td className={about("total")}>{figure(invoice.total ?? "0")}</td>
          </tr>
        </tfoot>
      </table>
    </div>
  );
}

const DECIDED = { confirmed: "Confirmed", dismissed: "Dismissed" };

function Findings({
  invoice,
  selected,
  select,
}: {
  invoice: InvoiceDetail;
  selected: Finding | undefined;
  select: (id: string) => void;
}) {
  const client = useQueryClient();
  const user = useSession();
  const decide = useMutation({
    mutationFn: ({ id, status }: { id: string; status: "confirmed" | "dismissed" }) => api.decideFinding(id, status),
    onSuccess: (updated) => {
      client.setQueryData(["invoice", updated.id], updated);
      void client.invalidateQueries({ queryKey: ["invoices"] });
    },
  });
  return (
    <ul className="findings">
      {invoice.findings.map((f) => (
        <li key={f.id} className={f.status}>
          <button type="button" className="finding" aria-expanded={f === selected} onClick={() => select(f.id)}>
            <span>{f.title}</span>
            {Number(f.amount) > 0 && <strong>{money(f.amount, invoice.currency)}</strong>}
          </button>
          {f === selected && (
            <div className="evidence">
              <p>{f.detail}</p>
              {f.clause_text && (
                <blockquote>
                  <cite>
                    Clause {f.clause_ref}
                    {f.clause_heading && `, ${f.clause_heading}`}
                  </cite>
                  <Quoted text={f.clause_text} quote={f.quote} />
                </blockquote>
              )}
              {f.status === "open" ? (
                canDecide(user) && (
                  <div className="actions">
                    <button
                      type="button"
                      disabled={decide.isPending}
                      onClick={() => decide.mutate({ id: f.id, status: "confirmed" })}
                    >
                      Confirm finding
                    </button>
                    <button
                      type="button"
                      className="quiet"
                      disabled={decide.isPending}
                      onClick={() => decide.mutate({ id: f.id, status: "dismissed" })}
                    >
                      Dismiss
                    </button>
                  </div>
                )
              ) : (
                <p className="note">
                  {DECIDED[f.status]} by {f.decided_by}
                </p>
              )}
              <Problem error={decide.error} />
            </div>
          )}
        </li>
      ))}
    </ul>
  );
}

export function InvoicePage() {
  const { id = "" } = useParams();
  const [choice, setChoice] = useState<string>();
  const invoice = useQuery({
    queryKey: ["invoice", id],
    queryFn: () => api.invoice(id),
    refetchInterval: (q) => (q.state.data?.status === "processing" ? 1500 : false),
  });
  const settled = invoice.data && invoice.data.status !== "processing";
  const approvals = useQuery({
    queryKey: ["approvals", id],
    queryFn: () => api.approvals(id),
    enabled: settled,
  });
  const events = useQuery({ queryKey: ["events", id], queryFn: () => api.events(id), enabled: settled });

  if (invoice.isPending) return <Loading what="invoice" />;
  if (invoice.error) return <Problem error={invoice.error} retry={() => invoice.refetch()} />;
  const data = invoice.data;
  const selected = data.findings.find((f) => f.id === choice) ?? data.findings[0];

  return (
    <>
      <header className="page">
        <div>
          <h1>{data.number ?? data.filename}</h1>
          <p>
            {data.supplier_name}, checked against{" "}
            <Link to={`/contracts/${data.contract_id}`}>{data.contract_title}</Link>
            {data.invoice_date && `, dated ${day(data.invoice_date)}`}
          </p>
        </div>
        <Status of={data.status} />
      </header>
      {data.status === "processing" && (
        <p className="loading" role="status">
          Reading the invoice and finding the matching clauses. This page updates by itself.
        </p>
      )}
      {data.error && (
        <div className="problem" role="alert">
          <p>{data.error}</p>
        </div>
      )}
      {data.warning && (
        <div className="warning" role="alert">
          <strong>Possible hidden instructions.</strong> {data.warning} The agents were still limited to what policy
          allows; see the steps below.
        </div>
      )}
      {settled && data.status !== "failed" && (
        <div className="audit">
          <Sheet invoice={data} selected={selected} />
          <section aria-labelledby="findings">
            {data.findings.length ? (
              <>
                <h2 id="findings">
                  {Number(data.at_risk) > 0 ? `${money(data.at_risk, data.currency)} in question` : "Findings"}
                </h2>
                <Findings invoice={data} selected={selected} select={setChoice} />
              </>
            ) : (
              <>
                <h2 id="findings">Nothing to dispute</h2>
                <p>Every price matches the contract and the figures add up.</p>
              </>
            )}
          </section>
        </div>
      )}
      {!!approvals.data?.length && (
        <section>
          <h2>Drafted for the supplier</h2>
          {approvals.data.map((a) => (
            <ApprovalCard key={a.id} approval={a} />
          ))}
        </section>
      )}
      {!!events.data?.length && (
        <details className="steps">
          <summary>What the agents did ({events.data.length} steps)</summary>
          <EventList events={events.data.toReversed()} />
        </details>
      )}
    </>
  );
}
