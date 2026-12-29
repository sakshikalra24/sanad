import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { FormEvent } from "react";
import { Link } from "react-router";
import { api } from "../api";
import { day } from "../format";
import { canDecide, useSession } from "../session";
import { Empty, Field, Loading, Problem, Status } from "../ui";

export function ContractsPage() {
  const client = useQueryClient();
  const user = useSession();
  const contracts = useQuery({
    queryKey: ["contracts"],
    queryFn: api.contracts,
    refetchInterval: (q) => (q.state.data?.some((c) => c.status === "processing") ? 1500 : false),
  });
  const add = useMutation({
    mutationFn: api.addContract,
    onSuccess: () => client.invalidateQueries({ queryKey: ["contracts"] }),
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    add.mutate(new FormData(form), { onSuccess: () => form.reset() });
  }

  return (
    <>
      <h1>Contracts</h1>
      {canDecide(user) && (
        <form className="strip" onSubmit={submit}>
          <Field label="Contract name" name="title" required maxLength={200} />
          <Field label="Supplier" name="supplier_name" required maxLength={200} />
          <Field label="Supplier billing email" name="supplier_email" type="email" required />
          <Field label="Contract file" name="file" type="file" accept=".pdf,.txt" required />
          <button disabled={add.isPending}>{add.isPending ? "Uploading…" : "Add contract"}</button>
          <p className="hint">Agents may only draft emails to the billing email you enter here.</p>
          <Problem error={add.error} />
        </form>
      )}
      {contracts.isPending && <Loading what="contracts" />}
      <Problem error={contracts.error} retry={() => contracts.refetch()} />
      {contracts.data?.length === 0 && (
        <Empty title="No contracts yet">Add a signed contract as a PDF or text file. Its clauses become searchable.</Empty>
      )}
      {!!contracts.data?.length && (
        <div className="scroll">
          <table className="ledger">
            <thead>
              <tr>
                <th>Contract</th>
                <th>Supplier</th>
                <th>Billing email</th>
                <th>Added</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {contracts.data.map((c) => (
                <tr key={c.id}>
                  <td>
                    <Link to={`/contracts/${c.id}`}>{c.title}</Link>
                  </td>
                  <td>{c.supplier_name}</td>
                  <td>{c.supplier_email}</td>
                  <td>{day(c.created_at)}</td>
                  <td>
                    <Status of={c.status} /> {c.error}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
