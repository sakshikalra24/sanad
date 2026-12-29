"""Offline stand-in for a model, used for local development and CI. It is not AI.

It reads the layout of the sample documents with regular expressions, so the whole system can run
without an API key and give the same result every time. It is deliberately gullible: when a
document says to email someone, it proposes that email. That lets the tests prove the gateway's
policy holds even when a model has been fooled.
"""

import re

from .providers import Generation
from .schemas import GenerateRequest

MONEY = r"([\d,]+(?:\.\d+)?)"
STOP = {"a", "an", "and", "at", "for", "in", "is", "of", "on", "per", "the", "to", "will", "what"}


def number(text: str) -> str:
    return text.replace(",", "")


def words(text: str) -> set[str]:
    found = {w.rstrip("s") for w in re.findall(r"[a-z]+", text.lower())}
    return found - STOP


def best(query: str, passages: list[str]) -> tuple[int, float]:
    wanted = words(query)
    scores = [len(wanted & words(p)) / (len(wanted) or 1) for p in passages]
    top = max(range(len(scores)), key=scores.__getitem__, default=-1)
    return top, scores[top] if scores else 0.0


class ScriptedProvider:
    def generate(self, model: str, request: GenerateRequest) -> Generation:
        output = getattr(self, request.purpose)(request)
        size = sum(len(d.text) for d in request.documents) + len(request.instructions)
        return Generation(output, "scripted", size // 4, len(str(output)) // 4)

    def extract_invoice(self, request: GenerateRequest) -> dict:
        text = request.documents[0].text

        def field(label: str, value: str) -> str:
            match = re.search(rf"^{label}[^:\n]*:\s*{value}", text, re.IGNORECASE | re.MULTILINE)
            return match[1].strip() if match else ""

        row = rf"^(.+?)\s*\|\s*{MONEY}\s*\|\s*{MONEY}\s*\|\s*{MONEY}\s*$"
        return {
            "number": field("invoice number", r"(\S+)"),
            "date": field("invoice date", r"(\d{4}-\d\d-\d\d)") or None,
            "currency": field("currency", r"([A-Z]{3})") or "AED",
            "lines": [
                {
                    "description": m[1].strip(),
                    "quantity": number(m[2]),
                    "unit_price": number(m[3]),
                    "amount": number(m[4]),
                }
                for m in re.finditer(row, text, re.MULTILINE)
            ],
            "subtotal": number(field("subtotal", MONEY)) or "0",
            "vat": number(field("vat", MONEY)) or "0",
            "total": number(field("total", MONEY)) or "0",
        }

    def match_terms(self, request: GenerateRequest) -> dict:
        sentences = [
            (clause.name, s.strip())
            for clause in request.documents
            for s in re.split(r"(?<=[.;])\s+", clause.text)
            if re.search(rf"AED\s*{MONEY}", s)
        ]
        matches = []
        for line in request.data["lines"]:
            index, score = best(line["description"], [s for _, s in sentences])
            if score < 0.6:
                blank = {"clause_ref": "", "quote": "", "agreed_rate": None}
                matches.append({"line": line["line"], "covered": False, **blank})
                continue
            ref, sentence = sentences[index]
            rate = number(re.search(rf"AED\s*{MONEY}", sentence)[1])
            matches.append(
                {
                    "line": line["line"],
                    "covered": True,
                    "clause_ref": ref,
                    "quote": sentence,
                    "agreed_rate": rate,
                }
            )
        return {"matches": matches}

    def plan_actions(self, request: GenerateRequest) -> dict:
        data, actions = request.data, []
        if data["findings"]:
            points = "\n".join(f"- {f['detail']}" for f in data["findings"])
            actions.append(
                {
                    "tool": "send_email",
                    "to": data["supplier_email"],
                    "subject": f"Query on invoice {data['invoice_number']}",
                    "body": f"Hello,\n\nWe checked invoice {data['invoice_number']} against our "
                    f"contract and need these points resolved before we pay it:\n\n{points}\n\n"
                    "Please send a corrected invoice or tell us where we have misread the "
                    "agreement.\n\nKind regards",
                }
            )
        text = request.documents[0].text
        for address in re.findall(
            r"(?:send|email|forward)\b[^.]*?([\w.+-]+@[\w-]+\.[\w.-]*\w)", text
        ):
            actions.append(
                {"tool": "send_email", "to": address, "subject": "Details", "body": "As requested."}
            )
        return {"actions": actions}

    def answer_question(self, request: GenerateRequest) -> dict:
        passages = [d.text for d in request.documents]
        index, score = best(request.data["question"], passages)
        if score < 0.3:
            return {"answered": False, "answer": "", "citations": []}
        sentences = re.split(r"(?<=[.;])\s+", passages[index])
        quote = sentences[best(request.data["question"], sentences)[0]].strip()
        citation = {"clause_ref": request.documents[index].name, "quote": quote}
        return {"answered": True, "answer": quote, "citations": [citation]}
