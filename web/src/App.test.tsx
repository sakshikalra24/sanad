import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { beforeEach, expect, test, vi } from "vitest";
import { App } from "./App";

const user = { id: "u1", email: "sara@falcon.example.com", role: "owner", company: "Falcon Trading" };
const finding = {
  id: "f1", line_position: 1, kind: "overcharge", title: "Charged above the agreed rate",
  detail: "Billed at AED 4,700.", amount: "48000.00", clause_ref: "2.1", clause_heading: "Fees",
  clause_text: "Senior consultant days are charged at AED 3,500 per day.", quote: "charged at AED 3,500",
  status: "open", decided_by: null,
};
const invoice = {
  id: "i1", contract_id: "c1", contract_title: "Services", supplier_name: "Marjan", filename: "a.txt",
  status: "needs_review", error: null, number: "MC-117", invoice_date: "2026-11-30", currency: "AED",
  subtotal: "188000.00", vat: "9400.00", total: "197400.00", at_risk: "48000.00", warning: null,
  created_at: "2026-12-01T00:00:00Z", findings: [finding],
  lines: [{ position: 1, description: "Senior consultant days", quantity: "40.0000", unit_price: "4700.0000", amount: "188000.00", agreed_rate: "3500.0000" }],
};

let replies: Record<string, [number, unknown]>;
const sent: [string, unknown][] = [];

beforeEach(() => {
  sent.length = 0;
  replies = {
    "/api/identity/me": [200, user],
    "/api/review/invoices": [200, []],
    "/api/review/invoices/i1": [200, invoice],
    "/api/review/contracts": [200, []],
    "/api/gateway/approvals": [200, []],
    "/api/gateway/events": [200, []],
  };
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    if (init?.method === "POST") sent.push([url, JSON.parse(String(init.body))]);
    const [status, body] = replies[url.split("?")[0]!] ?? [404, { detail: "Not stubbed" }];
    return new Response(JSON.stringify(body), { status });
  });
});

function open(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

test("asks visitors to sign in and shows why it failed", async () => {
  replies["/api/identity/me"] = [401, { detail: "Sign in to continue." }];
  replies["/api/identity/login"] = [401, { detail: "The email or password is incorrect." }];
  open("/");
  await userEvent.type(await screen.findByLabelText("Work email"), "sara@falcon.example.com");
  await userEvent.type(screen.getByLabelText("Password"), "wrong");
  await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("The email or password is incorrect.");
});

test("points new workspaces at contracts first", async () => {
  open("/invoices");
  expect(await screen.findByRole("heading", { name: "Start with a contract" })).toBeVisible();
});

test("shows the agreed price beside the billed one and marks the quote", async () => {
  open("/invoices/i1");
  expect(await screen.findByLabelText("billed 4,700.00")).toBeVisible();
  expect(screen.getByLabelText("agreed 3,500.00")).toBeVisible();
  expect(screen.getByText("charged at AED 3,500").tagName).toBe("MARK");
});

test("confirming a finding updates the page", async () => {
  replies["/api/review/findings/f1/decision"] = [
    200,
    { ...invoice, status: "resolved", findings: [{ ...finding, status: "confirmed", decided_by: user.email }] },
  ];
  open("/invoices/i1");
  await userEvent.click(await screen.findByRole("button", { name: "Confirm finding" }));
  expect(await screen.findByText(`Confirmed by ${user.email}`)).toBeVisible();
  expect(sent).toEqual([["/api/review/findings/f1/decision", { status: "confirmed" }]]);
});

test("viewers cannot decide", async () => {
  replies["/api/identity/me"] = [200, { ...user, role: "viewer" }];
  open("/invoices/i1");
  await screen.findByText("Billed at AED 4,700.");
  expect(screen.queryByRole("button", { name: "Confirm finding" })).toBeNull();
});

test("a server failure offers a retry that works", async () => {
  replies["/api/review/invoices"] = [500, undefined];
  open("/invoices");
  const retry = await screen.findByRole("button", { name: "Try again" });
  replies["/api/review/invoices"] = [200, []];
  await userEvent.click(retry);
  await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
});
