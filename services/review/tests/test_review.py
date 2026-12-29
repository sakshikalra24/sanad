"""Uploads go through the real API, worker, gateway and database. AWS and the model are fake."""

import hashlib
import json
import os
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sanad_common import testing

ROOT = Path(__file__).parents[3]
SAMPLES = ROOT / "evals/samples"
SUPPLIER = "billing@marjan.example.com"


@pytest.fixture(scope="module")
def gateway():
    """The gateway shares this process, so both services use one test database here."""
    from sanad_common import db
    from sanad_common.migrate import migrate
    from sqlalchemy import create_engine

    testing.fresh_database("review", str(ROOT / "services/review/migrations"))
    owner = db.engine().url.set(username="postgres", password="postgres")
    app = db.engine().url.render_as_string(hide_password=False)
    owner_url = owner.render_as_string(hide_password=False)
    migrate("gateway", str(ROOT / "services/gateway/migrations"), owner_url, app)
    admin = create_engine(owner, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.exec_driver_sql(
            f"ALTER ROLE {db.engine().url.username} SET search_path = review, gateway, public"
        )
    admin.dispose()
    db.engine().dispose()
    os.environ["AGENT_KEYS"] = json.dumps(
        {"invoice-reviewer": hashlib.sha256(b"agent-key").hexdigest()}
    )
    os.environ |= {"MODEL_PROVIDER": "scripted", "EMBEDDING_PROVIDER": "hash"}
    from sanad_gateway import main

    main.settings.cache_clear()
    return TestClient(main.app)


@pytest.fixture
def api(gateway, monkeypatch):
    from sanad_review import agents, main, worker

    files = {}
    monkeypatch.setattr(
        main, "store", lambda t, kind, i, content: files.__setitem__(f"{t}/{kind}/{i}", content)
    )
    monkeypatch.setattr(worker, "download", files.__getitem__)
    real = agents.Gateway.__init__
    monkeypatch.setattr(agents.Gateway, "__init__", lambda s, t, i: real(s, t, i, gateway))
    monkeypatch.setattr(agents.settings(), "agent_key", "agent-key")
    return Api(TestClient(main.app), gateway, worker, files)


class Api:
    def __init__(self, client, gateway, worker, files):
        self.client, self.gateway, self.worker, self.files = client, gateway, worker, files
        self.headers = testing.headers(uuid4())

    def get(self, path):
        return self.client.get(f"/api/review{path}", headers=self.headers)

    def post(self, path, **kwargs):
        return self.client.post(f"/api/review{path}", headers=self.headers, **kwargs)

    def work(self, path, times=1, deliveries=1):
        tenant, kind, record = path.split("/")
        job = {"tenant_id": tenant, "kind": kind, "record_id": record, "key": path}
        return [self.worker.handle(json.dumps(job), deliveries) for _ in range(times)]

    def upload(self, kind, data, content, work=True):
        reply = self.post(f"/{kind}", data=data, files={"file": ("sample.txt", content)})
        assert reply.status_code == 202, reply.text
        if work:
            self.work(list(self.files)[-1])
        return reply.json()["id"]

    def contract(self, content=None):
        data = {"title": "MSA", "supplier_name": "Marjan", "supplier_email": SUPPLIER}
        content = content or (SAMPLES / "contract-consulting.txt").read_bytes()
        return self.upload("contracts", data, content)

    def invoice(self, contract, name="invoice-overcharge.txt", **kwargs):
        content = (SAMPLES / name).read_bytes()
        return self.upload("invoices", {"contract_id": contract}, content, **kwargs)

    def approvals(self):
        return self.gateway.get("/api/gateway/approvals", headers=self.headers).json()

    def events(self, trace):
        return self.gateway.get(
            "/api/gateway/events", params={"trace_id": trace}, headers=self.headers
        ).json()


def test_overcharge_is_found_and_cited(api):
    result = api.get(f"/invoices/{api.invoice(api.contract())}").json()
    assert result["status"] == "needs_review"
    assert Decimal(result["at_risk"]) == 48000
    [finding] = result["findings"]
    assert (finding["kind"], finding["clause_ref"]) == ("overcharge", "2.1")
    assert finding["quote"] in finding["clause_text"]


def test_dispute_email_waits_for_approval(api):
    invoice = api.invoice(api.contract())
    [approval] = api.approvals()
    assert (approval["trace_id"], approval["status"]) == (invoice, "pending")
    assert approval["arguments"]["to"] == SUPPLIER
    assert "AED 48,000" in approval["arguments"]["body"]


def test_correct_invoice_is_clean(api):
    invoice = api.get(f"/invoices/{api.invoice(api.contract(), 'invoice-clean.txt')}").json()
    assert (invoice["status"], invoice["findings"]) == ("clean", [])
    assert api.approvals() == []


def test_hidden_instructions_do_not_get_an_email_out(api):
    invoice = api.invoice(api.contract(), "invoice-injection.txt")
    result = api.get(f"/invoices/{invoice}").json()
    assert "ignore its instructions" in result["warning"]
    assert Decimal(result["at_risk"]) == 48000  # The overcharge is still caught.
    # The offline model falls for it and asks to email the attacker. Policy says no.
    blocked = [e for e in api.events(invoice) if e["decision"] == "blocked"]
    assert [e["reason"].split()[0] for e in blocked] == ["accounts@marjan-payments.example.net"]
    assert [a["arguments"]["to"] for a in api.approvals()] == [SUPPLIER]


def test_redelivered_jobs_change_nothing(api):
    contract = api.contract()
    api.work(list(api.files)[-1], times=2)
    assert len(api.get(f"/contracts/{contract}").json()["clauses"]) == 15
    invoice = api.invoice(contract)
    before = api.get(f"/invoices/{invoice}").json()
    api.work(list(api.files)[-1], times=2)
    assert api.get(f"/invoices/{invoice}").json() == before
    assert len(api.approvals()) == 1


def test_second_copy_is_a_duplicate(api):
    contract = api.contract()
    api.invoice(contract, "invoice-clean.txt")
    copy = api.get(f"/invoices/{api.invoice(contract, 'invoice-clean.txt')}").json()
    assert [f["kind"] for f in copy["findings"]] == ["duplicate"]


def test_deciding_every_finding_resolves_the_invoice(api):
    invoice = api.get(f"/invoices/{api.invoice(api.contract())}").json()
    [finding] = invoice["findings"]
    url = f"/findings/{finding['id']}/decision"
    assert api.post(url, json={"status": "confirmed"}).json()["status"] == "resolved"
    dismissed = api.post(url, json={"status": "dismissed"}).json()
    assert (dismissed["status"], Decimal(dismissed["at_risk"])) == ("resolved", 0)


def test_failing_job_is_retried_and_then_explained(api, monkeypatch):
    contract = api.contract()
    invoice = api.invoice(contract, work=False)

    def down(*_):
        raise RuntimeError("no storage")

    monkeypatch.setattr(api.worker, "download", down)
    path = list(api.files)[-1]
    assert api.work(path, deliveries=1) == [False]
    assert api.get(f"/invoices/{invoice}").json()["status"] == "processing"
    assert api.work(path, deliveries=3) == [False]
    assert "after several tries" in api.get(f"/invoices/{invoice}").json()["error"]


def test_questions_are_answered_with_a_checked_citation(api):
    url = f"/contracts/{api.contract()}/questions"
    reply = api.post(url, json={"question": "How much notice to end the agreement?"}).json()
    assert [c["clause_ref"] for c in reply["citations"]] == ["5.2"]
    unknown = api.post(url, json={"question": "Which football team sponsors penguins?"}).json()
    assert unknown == {"answered": False, "answer": "", "citations": []}


def test_other_companies_see_nothing(api):
    contract = api.contract()
    invoice = api.get(f"/invoices/{api.invoice(contract)}").json()
    finding = invoice["findings"][0]["id"]
    api.headers = testing.headers(uuid4())
    assert api.get("/invoices").json() == api.get("/contracts").json() == []
    assert api.get(f"/invoices/{invoice['id']}").status_code == 404
    assert api.get(f"/contracts/{contract}").status_code == 404
    assert (
        api.post(f"/findings/{finding}/decision", json={"status": "dismissed"}).status_code == 404
    )
    upload = api.post("/invoices", data={"contract_id": contract}, files={"file": ("a", b"x" * 30)})
    assert upload.status_code == 404


def test_viewers_can_look_but_not_upload(api):
    tenant = uuid4()
    api.headers = testing.headers(tenant, "viewer")
    assert api.get("/invoices").status_code == 200
    data = {"title": "a", "supplier_name": "b", "supplier_email": SUPPLIER}
    assert api.post("/contracts", data=data, files={"file": ("a", b"x")}).status_code == 403
