import { useId, type InputHTMLAttributes, type ReactNode } from "react";
import { ApiError, type InvoiceStatus } from "./api";

export function Field({ label, hint, ...input }: { label: string; hint?: string } & InputHTMLAttributes<HTMLInputElement>) {
  const id = useId();
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <input id={id} aria-describedby={hint ? `${id}-hint` : undefined} {...input} />
      {hint && <small id={`${id}-hint`}>{hint}</small>}
    </div>
  );
}

export function Problem({ error, retry }: { error: unknown; retry?: () => void }) {
  if (!error) return null;
  return (
    <div className="problem" role="alert">
      <p>{error instanceof ApiError ? error.message : "Something went wrong on this page."}</p>
      {retry && (
        <button type="button" className="quiet" onClick={retry}>
          Try again
        </button>
      )}
    </div>
  );
}

export const Loading = ({ what }: { what: string }) => (
  <p className="loading" role="status">
    Loading {what}…
  </p>
);

export const Empty = ({ title, children }: { title: string; children: ReactNode }) => (
  <div className="empty">
    <h2>{title}</h2>
    <p>{children}</p>
  </div>
);

const STATUS: Record<InvoiceStatus | "ready", [string, string]> = {
  processing: ["Reading", "wait"],
  needs_review: ["Needs review", "bad"],
  clean: ["Matches contract", "good"],
  resolved: ["Reviewed", "done"],
  failed: ["Could not read", "bad"],
  ready: ["Ready", "good"],
};

export function Status({ of }: { of: InvoiceStatus | "ready" }) {
  const [label, tone] = STATUS[of];
  return <span className={`status ${tone}`}>{label}</span>;
}

/** Shows a clause with the words that matter marked, as a reader would with a highlighter. */
export function Quoted({ text, quote }: { text: string; quote: string | null }) {
  const words = quote?.trim().split(/\s+/).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const found = words?.length ? new RegExp(words.join("\\s+"), "i").exec(text) : null;
  if (!found) return <>{text}</>;
  return (
    <>
      {text.slice(0, found.index)}
      <mark>{found[0]}</mark>
      {text.slice(found.index + found[0].length)}
    </>
  );
}
