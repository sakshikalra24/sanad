import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api } from "../api";
import { Field, Problem } from "../ui";

export function SignInPage() {
  const client = useQueryClient();
  const [creating, setCreating] = useState(false);
  const enter = useMutation({
    mutationFn: (body: object) => (creating ? api.register(body) : api.login(body)),
    onSuccess: (user) => client.setQueryData(["me"], user),
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    enter.mutate(Object.fromEntries(new FormData(event.currentTarget)));
  }

  return (
    <main className="entry">
      <section className="pitch">
        <p className="brand">
          Sanad <span lang="ar">سند</span>
        </p>
        <h1>Every invoice, checked against the contract behind it</h1>
        {/* A worked example of what the product does, so it is described for screen readers too. */}
        <div className="specimen" role="img" aria-label="Example: 40 senior consultant days billed at 4,700 each, corrected to the agreed 3,500. Clause 2.1 sets the rate. AED 48,000 overcharged.">
          <div className="row">
            <span>Senior consultant days</span>
            <span>40</span>
            <span className="wrong">
              <s>4,700</s>
              <b>3,500</b>
            </span>
          </div>
          <p>
            Clause 2.1 <mark>charged at AED 3,500 per day</mark>
          </p>
          <strong>AED 48,000 overcharged</strong>
        </div>
      </section>
      <form onSubmit={submit}>
        <h2>{creating ? "Create a workspace" : "Sign in"}</h2>
        {creating && <Field label="Company" name="company" required minLength={2} autoComplete="organization" />}
        <Field label="Work email" name="email" type="email" required autoComplete="email" />
        <Field
          label="Password"
          name="password"
          type="password"
          required
          minLength={creating ? 10 : undefined}
          hint={creating ? "At least 10 characters" : undefined}
          autoComplete={creating ? "new-password" : "current-password"}
        />
        <Problem error={enter.error} />
        <button disabled={enter.isPending}>{creating ? "Create workspace" : "Sign in"}</button>
        <button
          type="button"
          className="quiet"
          onClick={() => {
            setCreating(!creating);
            enter.reset();
          }}
        >
          {creating ? "I already have an account" : "Create a new workspace"}
        </button>
      </form>
    </main>
  );
}
