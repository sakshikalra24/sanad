import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, type FormEvent } from "react";
import { Link } from "react-router";
import { api, type Contract } from "../api";
import { day, money } from "../format";
import { canDecide, useSession } from "../session";
import { Empty, Field, Loading, Problem, Status } from "../ui";

function AddInvoice({ contracts }: { contracts: Contract[] }) {
  const client = useQueryClient();
  const id = useId();
  const add = useMutation({
    mutationFn: api.addInvoice,
    onSuccess: () => client.invalidateQueries({ queryKey: ["invoices"] }),
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    add.mutate(new FormData(form), { onSuccess: () => form.reset() });
  }

  return (
    <form className="strip" onSubmit={submit}>
      <div className="field">
        <label htmlFor={id}>Contract</label>
        <select id={id} name="contract_id" required>
          {contracts.map((c) => (
            <option key={c.id} value={c.id}>
              {c.supplier_name}, {c.title}
            </option>
          ))}
        </select>
      </div>
      <Field label="Invoice file" name="file" type="file" accept=".pdf,.txt" required />
      <button disabled={add.isPending}>{add.isPending ? "Uploading…" : "Check invoice"}</button>
      <Problem error={add.error} />
    </form>
  );
}

export function InvoicesPage() {
  const user = useSession();
  const invoices = useQuery({
    queryKey: ["invoices"],
    queryFn: api.invoices,
    refetchInterval: (q) => (q.state.data?.some((i) => i.status === "processing") ? 1500 : false),
  });
  const contracts = useQuery({ queryKey: ["contracts"], queryFn: api.contracts });
  const ready = contracts.data?.filter((c) => c.status === "ready") ?? [];

  return (
    <>
      <h1>Invoices</h1>
      {ready.length > 0 && canDecide(user) && <AddInvoice contracts={ready} />}
      {invoices.isPending && <Loading what="invoices" />}
      <Problem error={invoices.error} retry={() => invoices.refetch()} />
      {invoices.data?.length === 0 &&
        (ready.length ? (
          <Empty title="No invoices yet">Upload one above to check its prices against the contract.</Empty>
        ) : (
          <Empty title="Start with a contract">
            Invoices are checked against a contract. <Link to="/contracts">Add a contract</Link> first.
          </Empty>
        ))}
      {!!invoices.data?.length && (
        <div className="scroll">
          <table className="ledger">
            <thead>
              <tr>
                <th>Invoice</th>
                <th>Supplier</th>
                <th>Date</th>
                <th>Status</th>
                <th className="num">Total</th>
                <th className="num">In question</th>
              </tr>
            </thead>
            <tbody>
              {invoices.data.map((i) => (
                <tr key={i.id}>
                  <td>
                    <Link to={`/invoices/${i.id}`}>{i.number ?? i.filename}</Link>
                  </td>
                  <td>{i.supplier_name}</td>
                  <td>{day(i.invoice_date ?? i.created_at)}</td>
                  <td>
                    <Status of={i.status} />
                  </td>
                  <td className="num">{money(i.total, i.currency)}</td>
                  <td className="num red">{Number(i.at_risk) > 0 && money(i.at_risk, i.currency)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
