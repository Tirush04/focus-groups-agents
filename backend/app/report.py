"""Post-session work: the research readout and 1:1 persona interviews."""
from statistics import mean

from app import prompts
from app.quotes import check_quotes
from app.schemas import Persona, PersonaScore, StudySpec
from app.study import persona_system, transcript_blocks, user_msg


def score_stats(personas: list[Persona], scores: list[PersonaScore]) -> dict:
    """Deterministic numbers for the report — computed here, never by the model."""
    by_segment: dict[str, list[int]] = {}
    for p, s in zip(personas, scores, strict=True):
        by_segment.setdefault(p.segment, []).append(s.purchase_intent)
    return {
        "mean_intent": round(mean(s.purchase_intent for s in scores), 2),
        "intent_distribution": {str(k): sum(s.purchase_intent == k for s in scores) for k in range(1, 6)},
        "mean_intent_by_segment": {seg: round(mean(v), 2) for seg, v in by_segment.items()},
    }


async def write_report(llm, spec: StudySpec, personas: list[Persona], turns, scores, emit) -> str:
    use, offer = ("use", "would give") if spec.is_free else ("intent", "pays")
    exit_poll = "\n".join(
        f"- {p.name} ({p.segment}, {p.stance}): {use} {s.purchase_intent}/5, {offer} {s.willingness_to_pay}; "
        f"driver: {s.top_driver}; objection: {s.top_objection}; \"{s.quote}\""
        for p, s in zip(personas, scores, strict=True))
    content = [{"type": "text", "text": f"Study spec:\n{spec.model_dump_json(indent=2)}"},
               *transcript_blocks(turns, personas),
               {"type": "text", "text": f"Exit poll:\n{exit_poll}\n\nStats: {score_stats(personas, scores)}"
                                        f"{' The product is free: the 1-5 score is likelihood to use it.' if spec.is_free else ''}"
                                        "\n\nWrite the readout."}]

    async def on_delta(text: str):
        await emit({"type": "report_delta", "text": text})

    report = await llm.stream_text(system=prompts.REPORT, messages=[{"role": "user", "content": content}],
                                   effort="high", on_delta=on_delta)
    said = [(personas[t.persona_idx].name, t.text) for t in turns if t.kind == "answer"]
    said += [(p.name, v) for p, s in zip(personas, scores, strict=True) for v in s.model_dump().values()
             if isinstance(v, str)]
    await emit({"type": "report", "markdown": report, "quotes": check_quotes(report, said)})
    return report


async def interview(llm, spec: StudySpec, personas: list[Persona], idx: int, turns, history: list[tuple],
                    message: str, on_delta) -> str:
    """history: prior (question, answer) pairs between the researcher and this persona."""
    system = persona_system(personas[idx], spec) + (
        "\n\nThe group session has ended. A researcher is now interviewing you one-on-one about it.")
    questions = [q for q, _ in history] + [message]
    messages = [user_msg(turns, personas, questions[0])]
    for (_, answer), q in zip(history, questions[1:], strict=True):
        messages += [{"role": "assistant", "content": answer}, {"role": "user", "content": q}]
    return await llm.stream_text(system=system, messages=messages, effort="low", on_delta=on_delta)
