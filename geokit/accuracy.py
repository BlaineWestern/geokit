"""AI accuracy audit: what do AI engines say about the brand, and is it true?

Asks each engine a set of brand questions, then has Claude check every claim
against a fact sheet you supply. Wrong claims are traced to the sources the
engine cited, so you know which pages or articles to fix or outreach to.
"""
from __future__ import annotations

from collections import Counter

from . import engines as eng
from .visibility import domain_of

DEFAULT_QUESTIONS = [
    "What is {brand}? Give me an overview of the company.",
    "What services or products does {brand} offer, and who are its typical customers?",
    "How big is {brand} (staff, offices, revenue) and who runs it?",
    "What are {brand}'s strengths and weaknesses compared with its competitors?",
    "Is {brand} a good choice? What do customers and reviews say?",
]

CHECK_SCHEMA = {
    "type": "object",
    "properties": {
        "claims": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "claim": {"type": "string"},
                    "verdict": {"type": "string", "enum": ["correct", "incorrect", "outdated", "unverifiable"]},
                    "correction": {"type": "string"},
                    "severity": {"type": "string", "enum": ["high", "medium", "low"]},
                    "fact": {"type": "string"},
                },
                "required": ["claim", "verdict", "correction", "severity", "fact"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["claims"],
    "additionalProperties": False,
}


def check(answer_text: str, brand: str, facts: list[str], model: str | None = None) -> list[dict]:
    from . import claude
    fact_text = "\n".join(f"- {f}" for f in facts)
    prompt = (
        f"You are checking what an AI assistant said about the company \"{brand}\".\n\n"
        f"Verified facts (treat as ground truth; if a claim conflicts with these it is incorrect or outdated):\n"
        f"{fact_text}\n\n<answer>\n{answer_text}\n</answer>\n\n"
        "List every factual claim the answer makes about the company. For each, give a verdict: correct, "
        "incorrect, outdated, or unverifiable (not covered by the facts). For incorrect or outdated claims, write "
        "the correction from the facts. Severity is high when the error could lose a customer (wrong services, "
        "wrong location, says the company closed or was acquired, wrong prices), medium for wrong numbers or "
        "names, low otherwise. Use an empty correction when none is needed. In fact, copy word for word the one "
        "verified fact the claim was checked against, or an empty string if no fact covers it."
    )
    return claude.judge_json(prompt, CHECK_SCHEMA, model=model or claude.DEFAULT_MODEL)["claims"]


def run(cfg: dict, engine_names: list[str] | None = None, progress=None) -> dict:
    brand = cfg["brand"]["name"]
    facts = cfg.get("facts") or []
    if not facts:
        raise ValueError("Add a 'facts:' list to the config: short, verified statements about the brand.")
    questions = [q.format(brand=brand) for q in (cfg.get("accuracy_questions") or DEFAULT_QUESTIONS)]
    eng_cfg = cfg.get("engines") or {"claude": {}}
    records = []
    for name in engine_names or list(eng_cfg):
        engine = eng.build(name, eng_cfg.get(name))
        for q in questions:
            ans = engine.ask(q)
            rec = {"engine": engine.name, "question": q, "answer": ans.to_dict()}
            if not ans.error and ans.text:
                try:
                    rec["claims"] = check(ans.text, brand, facts)
                except Exception as e:  # noqa: BLE001
                    rec["check_error"] = str(e)
            if progress:
                progress(engine.name, q, ans.error)
            records.append(rec)

    verdicts = Counter(c["verdict"] for r in records for c in r.get("claims", []))
    problems = []
    for r in records:
        for c in r.get("claims", []):
            if c["verdict"] in ("incorrect", "outdated"):
                problems.append({
                    "engine": r["engine"], "question": r["question"], **c,
                    "sources": sorted({domain_of(x.get("domain") or x["url"]) for x in r["answer"]["citations"]}),
                })
    problems.sort(key=lambda p: {"high": 0, "medium": 1, "low": 2}[p["severity"]])
    checked = sum(verdicts.values()) or 1
    return {
        "brand": brand,
        "summary": {
            "claims_checked": sum(verdicts.values()),
            "verdicts": dict(verdicts),
            "accuracy_rate": round(verdicts["correct"] / checked, 3),
            "error_rate": round((verdicts["incorrect"] + verdicts["outdated"]) / checked, 3),
            "sources_behind_errors": Counter(s for p in problems for s in p["sources"]).most_common(15),
        },
        "problems": problems,
        "records": records,
    }
