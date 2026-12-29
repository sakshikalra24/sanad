import { useMutation, useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useParams } from "react-router";
import { api, type ContractDetail } from "../api";
import { Field, Loading, Problem, Quoted, Status } from "../ui";

function Ask({ contract, onCite }: { contract: ContractDetail; onCite: (refs: Map<string, string>) => void }) {
  const ask = useMutation({
    mutationFn: (question: string) => api.ask(contract.id, question),
    onSuccess: (a) => onCite(new Map(a.citations.map((c) => [c.clause_ref, c.quote]))),
  });
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    ask.mutate(String(new FormData(event.currentTarget).get("question")));
  }
  return (
    <section className="ask">
      <form onSubmit={submit}>
        <Field
          label="Ask about this contract"
          name="question"
          placeholder="How much notice do we give to end it?"
          required
          minLength={3}
          maxLength={500}
        />
        <button disabled={ask.isPending}>{ask.isPending ? "Reading…" : "Ask"}</button>
      </form>
      <Problem error={ask.error} />
      <div aria-live="polite">
        {ask.data &&
          (ask.data.answered ? (
            <>
              <p className="answer">{ask.data.answer}</p>
              <p>
                Based on{" "}
                {ask.data.citations.map((c, n) => (
                  <span key={`${c.clause_ref}-${n}`}>
                    {n > 0 && ", "}
                    <a href={`#clause-${c.clause_ref}`}>clause {c.clause_ref}</a>
                  </span>
                ))}
              </p>
            </>
          ) : (
            <p className="answer">This contract does not say. Try asking with words the contract might use.</p>
          ))}
      </div>
    </section>
  );
}

export function ContractPage() {
  const { id = "" } = useParams();
  return <Contract key={id} id={id} />;
}

function Contract({ id }: { id: string }) {
  const [cited, setCited] = useState<Map<string, string>>(new Map());
  const contract = useQuery({
    queryKey: ["contract", id],
    queryFn: () => api.contract(id),
    refetchInterval: (q) => (q.state.data?.status === "processing" ? 1500 : false),
  });
  if (contract.isPending) return <Loading what="contract" />;
  if (contract.error) return <Problem error={contract.error} retry={() => contract.refetch()} />;
  const data = contract.data;
  return (
    <>
      <header className="page">
        <div>
          <h1>{data.title}</h1>
          <p>
            {data.supplier_name}, {data.supplier_email}
          </p>
        </div>
        <Status of={data.status} />
      </header>
      {data.error && (
        <div className="problem" role="alert">
          <p>{data.error}</p>
        </div>
      )}
      {data.status === "ready" && <Ask contract={data} onCite={setCited} />}
      <ol className="clauses">
        {data.clauses.map((c, n) => (
          <li key={c.id} id={`clause-${c.ref}`} className={cited.has(c.ref) ? "cited" : undefined}>
            {c.heading && c.heading !== data.clauses[n - 1]?.heading && <h2>{c.heading}</h2>}
            <span className="ref">{c.ref}</span>
            <p>
              <Quoted text={c.text} quote={cited.get(c.ref) ?? null} />
            </p>
          </li>
        ))}
      </ol>
    </>
  );
}
