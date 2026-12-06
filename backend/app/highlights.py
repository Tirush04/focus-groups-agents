"""Live good / bad / idea highlights: the model finds them, plain code verifies every quote."""
import re

from app import prompts
from app.db import TurnRow
from app.schemas import HighlightBatch, Persona, StudySpec

_FOLD = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-"})


def locate(quote: str, text: str) -> str | None:
    """The exact words of `text` that `quote` points at (ignoring case, spacing and curly punctuation), else None."""
    folded = text.translate(_FOLD).lower()
    words = quote.translate(_FOLD).lower().strip(" \"'.,;:!?").split()
    if len(words) < 2 or len(folded) != len(text):
        return None
    found = re.search(r"(?<!\w)" + r"\s+".join(map(re.escape, words)) + r"(?!\w)", folded)
    return text[found.start():found.end()] if found else None


async def find_highlights(llm, spec: StudySpec, personas: list[Persona], answers: list[TurnRow]) -> list[dict]:
    listing = "\n\n".join(f"[{a.persona_idx}] {personas[a.persona_idx].name} (round {a.round}): {a.text}"
                          for a in answers)
    request = f"Product: {spec.product_name}: {spec.summary}\n\nAnswers:\n\n{listing}"
    batch = await llm.parse(HighlightBatch, system=prompts.HIGHLIGHTS, effort="low",
                            messages=[{"role": "user", "content": [{"type": "text", "text": request}]}])
    out, seen = [], set()
    for h in batch.highlights:
        for a in answers:  # a quote only counts if that same panelist really said it
            exact = locate(h.quote, a.text) if a.persona_idx == h.persona else None
            if exact and (h.persona, exact) not in seen:
                seen.add((h.persona, exact))
                out.append({"persona": h.persona, "round": a.round, "kind": h.kind, "label": h.label.strip()[:40],
                            "quote": exact})
                break
    return out
