"""Brief analysis and panel recruitment."""
import base64

from app import prompts
from app.db import TurnRow
from app.llm import LLMError
from app.schemas import Persona, PersonaPanel, StudySpec


async def analyze_brief(llm, brief: str, pdf: bytes | None) -> StudySpec:
    content = []
    if pdf:
        content.append({"type": "document", "source": {
            "type": "base64", "media_type": "application/pdf", "data": base64.b64encode(pdf).decode()}})
    content.append({"type": "text", "text": f"Client brief:\n{brief}"})
    return await llm.parse(StudySpec, system=prompts.ANALYST,
                           messages=[{"role": "user", "content": content}], effort="medium")


async def generate_personas(llm, spec: StudySpec, n: int) -> list[Persona]:
    request = (
        f"Recruit exactly {n} panelists for this study.\n{spec.model_dump_json(indent=2)}\n\n"
        f"Spread them across the segments ({', '.join(spec.segments)}). Stance mix: roughly a third "
        "each of supporter, neutral and skeptic — at least one skeptic."
    )
    panel = await llm.parse(PersonaPanel, system=prompts.RECRUITER,
                            messages=[{"role": "user", "content": request}], effort="medium")
    if len(panel.personas) < n:
        raise LLMError(f"Recruiter returned {len(panel.personas)} personas, expected {n}.")
    return panel.personas[:n]


def persona_system(p: Persona, spec: StudySpec) -> str:
    return prompts.PERSONA.format(**p.model_dump(), product_name=spec.product_name, summary=spec.summary)


def transcript_blocks(turns: list[TurnRow], personas: list[Persona]) -> list[dict]:
    """One text block per turn, so the growing transcript stays a cacheable prefix."""
    def speaker(t):
        return "Moderator" if t.persona_idx is None else personas[t.persona_idx].name
    return [{"type": "text", "text": f"[Round {t.round}] {speaker(t)}: {t.text}"} for t in turns]


def user_msg(turns: list[TurnRow], personas: list[Persona], text: str) -> dict:
    """Transcript + this call's prompt. The cache breakpoint sits on the last transcript block, so
    the next call from the same system prompt re-reads everything before it instead of re-writing it."""
    blocks = transcript_blocks(turns, personas)
    if blocks:
        blocks[-1]["cache_control"] = {"type": "ephemeral"}
    return {"role": "user", "content": [*blocks, {"type": "text", "text": text}]}
