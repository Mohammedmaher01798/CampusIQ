"""Answer orchestration for the PoC /ask endpoint:
retrieve (filtered) -> abstain gate -> LLM draft -> validate -> regenerate once -> fallback.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import asdict, dataclass, field

from .. import config
from ..ingest.embed import embed_query
from ..llm.client import LlmClient, get_client
from ..llm.prompts import SYSTEM_PROMPT, build_feedback, build_user_prompt
from ..retrieval.filters import AccessContext
from ..retrieval.service import retrieve
from ..retrieval.vector import semantic_similarity
from .validator import ValidationResult, validate

INSUFFICIENT_EVIDENCE = (
    "I could not find enough evidence in the approved Zewail City documents to answer "
    "this question. Please check with the responsible academic office (for example the "
    "Registry or Academic Affairs) for confirmation."
)


@dataclass
class AnswerOutcome:
    answer: str
    abstained: bool
    validation_status: str
    validation_attempts: int
    regenerated: bool
    citations: list[dict]
    retrieved_ids: list[int]
    timings: dict
    best_semantic_sim: float
    provider: str
    model: str
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def _parse_draft_json(text: str) -> dict | None:
    t = (text or "").strip()
    if t.startswith("```"):
        t = re.sub(r"^```[a-zA-Z]*\s*", "", t)
        t = re.sub(r"\s*```$", "", t).strip()
    try:
        obj = json.loads(t)
    except Exception:
        i, j = t.find("{"), t.rfind("}")
        if i < 0 or j <= i:
            return None
        try:
            obj = json.loads(t[i:j + 1])
        except Exception:
            return None
    return obj if isinstance(obj, dict) else None


def _coerce_ids(value) -> list[int]:
    ids: list[int] = []
    if isinstance(value, list):
        for x in value:
            try:
                ids.append(int(x))
            except (TypeError, ValueError):
                continue
    return ids


def answer_question(conn, question: str, ctx: AccessContext, mode: str | None = None,
                    llm: LlmClient | None = None, top_k: int | None = None,
                    min_sim: float | None = None) -> AnswerOutcome:
    mode = mode or config.DEFAULT_ASK_MODE
    top_k = top_k or config.TOP_K_FINAL
    min_sim = config.ABSTAIN_MIN_SIM if min_sim is None else min_sim
    llm = llm or get_client()
    provider = llm.name
    model = getattr(llm, "model", "") or (config.LLM_MODEL if provider == "openai" else provider)

    t_start = time.perf_counter()
    t0 = time.perf_counter()
    qv_bge = embed_query("bge", question)
    embed_ms = (time.perf_counter() - t0) * 1000.0
    rows, rt = retrieve(conn, question, ctx, mode, top_k=top_k, qvecs={"bge": qv_bge})
    timings: dict = dict(rt)
    timings["embed_ms"] = round(float(rt.get("embed_ms", 0.0)) + embed_ms, 2)
    timings["retrieve_total_ms"] = round(float(rt.get("total_ms", 0.0)) + embed_ms, 2)
    timings.pop("total_ms", None)

    retrieved_ids = [int(r["id"]) for r in rows]
    best_sim = 0.0
    if rows:
        sims = semantic_similarity(conn, retrieved_ids, qv_bge)
        best_sim = max(sims.values()) if sims else 0.0
        for r in rows:
            r["sim"] = sims.get(r["id"], r.get("sim"))
    rows_by_id = {int(r["id"]): r for r in rows}
    passages_by_id = {int(r["id"]): (r["text"] or "") for r in rows}

    def finish(answer: str, abstained: bool, status: str, attempts: int, regenerated: bool,
               citations: list[dict], errors: list[str] | None = None,
               ttft: float | None = None, llm_ms: float | None = None) -> AnswerOutcome:
        timings["total_ms"] = round((time.perf_counter() - t_start) * 1000.0, 2)
        if ttft is not None:
            timings["ttft_ms"] = round(float(ttft), 2)
        if llm_ms is not None:
            timings["llm_ms"] = round(float(llm_ms), 2)
        return AnswerOutcome(
            answer=answer, abstained=abstained, validation_status=status,
            validation_attempts=attempts, regenerated=regenerated, citations=citations,
            retrieved_ids=retrieved_ids, timings=timings,
            best_semantic_sim=round(float(best_sim), 4), provider=provider, model=model,
            errors=errors or [],
        )

    # Evidence gate: no passage (or only weak passages) -> abstain without calling the LLM.
    if not rows or best_sim < min_sim:
        return finish(INSUFFICIENT_EVIDENCE, True, "abstained", 0, False, [])

    system = SYSTEM_PROMPT
    user = build_user_prompt(question, rows, facts=None)
    attempts = 0
    regenerated = False
    llm_ms_total = 0.0
    ttft_first: float | None = None
    validation: ValidationResult | None = None
    answer_text = ""
    cited: list[int] = []
    errors: list[str] = []

    for attempt in range(2):
        attempts += 1
        draft = llm.generate(system, user)
        llm_ms_total += draft.latency_ms
        if ttft_first is None:
            ttft_first = draft.ttft_ms
        if draft.error:
            return finish(
                "The answering service is temporarily unavailable. Please try again later.",
                True, "provider_error", attempts, regenerated, [], [draft.error],
                ttft_first, llm_ms_total,
            )
        obj = _parse_draft_json(draft.text)
        t_val = time.perf_counter()
        if obj is None:
            validation = ValidationResult(ok=False, errors=["malformed or non-JSON response"])
            errors = validation.errors
        elif obj.get("abstain") is True:
            timings["validation_ms"] = round(
                timings.get("validation_ms", 0.0) + (time.perf_counter() - t_val) * 1000.0, 2)
            return finish(INSUFFICIENT_EVIDENCE, True, "abstained_by_llm", attempts,
                          regenerated, [], None, ttft_first, llm_ms_total)
        else:
            answer_text = str(obj.get("answer") or "").strip()
            cited = _coerce_ids(obj.get("citations"))
            validation = validate(answer_text, cited, retrieved_ids, passages_by_id, facts_text="")
            timings["validation_ms"] = round(
                timings.get("validation_ms", 0.0) + (time.perf_counter() - t_val) * 1000.0, 2)
            errors = validation.errors
            if validation.ok:
                break
        if attempt == 0:
            regenerated = True
            user = user + build_feedback("; ".join(validation.errors))

    timings["regen_count"] = 1 if regenerated else 0

    if validation is not None and validation.ok:
        citations: list[dict] = []
        seen: set[int] = set()
        for cid in cited:
            if cid in seen or cid not in rows_by_id:
                continue
            seen.add(cid)
            r = rows_by_id[cid]
            citations.append({
                "chunk_id": cid,
                "document_id": int(r["document_id"]),
                "document_file": r.get("document_file"),
                "document_title": r.get("document_title"),
                "page": int(r["page"]),
                "passage": r.get("text"),
            })
        status = "regenerated" if regenerated else "passed"
        return finish(answer_text, False, status, attempts, regenerated, citations,
                      None, ttft_first, llm_ms_total)

    return finish(INSUFFICIENT_EVIDENCE, True, "fallback", attempts, regenerated, [],
                  errors, ttft_first, llm_ms_total)
