"""Post-session work: the research readout and 1:1 persona interviews."""
from statistics import mean

from app import prompts
from app.schemas import Persona, PersonaScore, StudySpec
from app.study import persona_system, transcript_blocks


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
    exit_poll = "\n".join(
        f"- {p.name} ({p.segment}, {p.stance}): intent {s.purchase_intent}/5, pays {s.willingness_to_pay}; "
        f"driver: {s.top_driver}; objection: {s.top_objection}; \"{s.quote}\""
        for p, s in zip(personas, scores, strict=True))
    content = [{"type": "text", "text": f"Study spec:\n{spec.model_dump_json(indent=2)}"},
               *transcript_blocks(turns, personas),
               {"type": "text", "text": f"Exit poll:\n{exit_poll}\n\nStats: {score_stats(personas, scores)}"
                                        "\n\nWrite the readout."}]

    async def on_delta(text: str):
        await emit({"type": "report_delta", "text": text})

    report = await llm.stream_text(system=prompts.REPORT, messages=[{"role": "user", "content": content}],
                                   effort="high", on_delta=on_delta)
    await emit({"type": "report", "markdown": report})
    return report


async def interview(llm, spec: StudySpec, personas: list[Persona], idx: int, turns, history: list[tuple],
                    message: str, on_delta) -> str:
    """history: prior (question, answer) pairs between the researcher and this persona."""
    system = persona_system(personas[idx], spec) + (
        "\n\nThe group session has ended. A researcher is now interviewing you one-on-one about it.")
    opener = transcript_blocks(turns, personas)
    messages: list[dict] = []
    for q, a in history:
        messages += [{"role": "user", "content": opener + [{"type": "text", "text": q}]},
                     {"role": "assistant", "content": a}]
        opener = []
    messages.append({"role": "user", "content": opener + [{"type": "text", "text": message}]})
    return await llm.stream_text(system=system, messages=messages, effort="low", on_delta=on_delta)
