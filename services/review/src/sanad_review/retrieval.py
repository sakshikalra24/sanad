"""Hybrid clause search: keywords find exact terms, vectors find paraphrases.

The two rankings are merged with reciprocal rank fusion, which needs no score calibration.
"""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text

SEARCH = text("""
    WITH terms AS (
        -- Match any word instead of all: an invoice line rarely repeats a clause exactly.
        SELECT NULLIF(replace(plainto_tsquery('english', :q)::text, '&', '|'), '')::tsquery AS q
    ), keyword AS (
        SELECT id, row_number() OVER (ORDER BY ts_rank_cd(search, terms.q) DESC, position) AS rank
        FROM clauses, terms WHERE contract_id = :c AND search @@ terms.q LIMIT 20
    ), semantic AS (
        SELECT id, row_number() OVER (ORDER BY embedding <=> CAST(:v AS vector), position) AS rank
        FROM clauses WHERE contract_id = :c LIMIT 20
    )
    SELECT c.id, c.ref, c.heading, c.text
    FROM clauses c LEFT JOIN keyword k USING (id) LEFT JOIN semantic s USING (id)
    WHERE k.id IS NOT NULL OR s.id IS NOT NULL
    ORDER BY coalesce(1.0 / (60 + k.rank), 0) + coalesce(1.0 / (60 + s.rank), 0) DESC, c.position
    LIMIT :n""")


@dataclass(frozen=True)
class Hit:
    id: UUID
    ref: str
    heading: str
    text: str


def search(s, contract_id: UUID, query: str, vector: list[float], limit: int = 4) -> list[Hit]:
    params = {"q": query, "v": str(vector), "c": contract_id, "n": limit}
    return [Hit(r.id, r.ref, r.heading, r.text) for r in s.execute(SEARCH, params)]
