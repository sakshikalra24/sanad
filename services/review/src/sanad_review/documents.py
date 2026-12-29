"""Turns uploaded files into text, and contract text into clauses."""

import io
import re
from dataclasses import dataclass

from pypdf import PdfReader
from pypdf.errors import PyPdfError

MAX_PAGES = 300
MAX_CLAUSE = 4_000


class UnreadableDocument(Exception):
    """The file will never work. Its message is shown to the person who uploaded it."""


def read_text(content: bytes) -> str:
    if content.startswith(b"%PDF-"):
        try:
            reader = PdfReader(io.BytesIO(content))
            if len(reader.pages) > MAX_PAGES:
                raise UnreadableDocument(f"This PDF has more than {MAX_PAGES} pages.")
            text = "\n".join(page.extract_text() for page in reader.pages)
        except PyPdfError as exc:
            raise UnreadableDocument("This PDF is damaged or password-protected.") from exc
    else:
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise UnreadableDocument("Upload a PDF or a UTF-8 text file.") from exc
    text = text.replace("\x00", "").strip()
    if len(text) < 20:
        raise UnreadableDocument(
            "No text found. If this is a scan, upload a version with selectable text."
        )
    return text


@dataclass(frozen=True)
class Clause:
    ref: str
    heading: str
    text: str


# "4." and "4.1" start a clause. A bare "30" does not: it is usually a wrapped "30 days".
NUMBERED = re.compile(
    r"^[ \t]*(\d{1,2}(?=[.)][ \t])|\d{1,2}(?:\.\d{1,2}){1,3})[.)]?[ \t]+(?=\S)", re.MULTILINE
)


def split_clauses(text: str) -> list[Clause]:
    """One clause per numbered paragraph, so a citation points at something a lawyer can find.

    A short numbered line such as "4. Fees" is a heading and is attached to the clauses under it.
    """
    marks = list(NUMBERED.finditer(text))
    if not marks:
        blocks = [b.strip() for b in re.split(r"\n\s*\n", text) if b.strip()]
        return [
            Clause(f"Paragraph {n}", "", part)
            for n, block in enumerate(blocks, 1)
            for part in pieces(block)
        ]
    clauses, headings = [], {}
    ends = [m.start() for m in marks[1:]] + [len(text)]
    for mark, end in zip(marks, ends, strict=True):
        ref = mark[1]
        body = re.sub(r"\s+", " ", text[mark.end() : end]).strip()
        if "." not in ref and len(body) < 80 and not body.endswith((".", ";")):
            headings[ref] = body
            continue
        heading = headings.get(ref.split(".")[0], "")
        clauses.extend(Clause(ref, heading, part) for part in pieces(body))
    return clauses


def pieces(text: str) -> list[str]:
    return [text[i : i + MAX_CLAUSE] for i in range(0, len(text), MAX_CLAUSE)]
