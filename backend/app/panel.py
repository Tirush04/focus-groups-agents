"""Runs one focus-group study: recruit -> first impressions -> moderated rounds -> exit poll -> report."""
import asyncio
import logging
from collections.abc import Awaitable, Callable

from sqlmodel import Session

from app import prompts
from app.db import PersonaRow, Study, TurnRow
from app.llm import LLMError
from app.report import score_stats, write_report
from app.schemas import ModeratorMove, Persona, PersonaScore, StudySpec
from app.study import analyze_brief, generate_personas, persona_system, transcript_blocks

log = logging.getLogger(__name__)
Emit = Callable[[dict], Awaitable[None]]


class StudyRun:
    def __init__(self, study_id: int, llm, engine, emit: Emit):
        self.study_id, self.llm, self.engine, self.emit = study_id, llm, engine, emit
        self.spec: StudySpec | None = None
        self.personas: list[Persona] = []
        self.turns: list[TurnRow] = []

    def _update(self, **fields) -> Study:
        with Session(self.engine) as s:
            study = s.get(Study, self.study_id)
            for k, v in fields.items():
                setattr(study, k, v)
            s.add(study)
            s.commit()
            s.refresh(study)
            return study

    async def _record(self, turn: TurnRow) -> None:
        with Session(self.engine) as s:
            s.add(turn)
            s.commit()
            s.refresh(turn)
        if turn.kind in ("question", "answer"):
            self.turns.append(turn)
        await self.emit({"type": "turn", "round": turn.round, "persona": turn.persona_idx,
                         "kind": turn.kind, "text": turn.text})
        await self.emit({"type": "cost", "usd": round(self.llm.cost_usd, 4)})

    async def run(self, pdf: bytes | None) -> None:
        try:
            study = self._update(status="running")
            await self.emit({"type": "status", "status": "running"})
            self.spec = await analyze_brief(self.llm, study.brief, pdf)
            self._update(spec_json=self.spec.model_dump_json())
            await self.emit({"type": "spec", "spec": self.spec.model_dump()})

            self.personas = await generate_personas(self.llm, self.spec, study.panel_size)
            with Session(self.engine) as s:
                s.add_all(PersonaRow(study_id=self.study_id, idx=i, data_json=p.model_dump_json())
                          for i, p in enumerate(self.personas))
                s.commit()
            await self.emit({"type": "personas", "personas": [p.model_dump() for p in self.personas]})

            await self._first_impressions()
            for r in range(1, study.rounds + 1):
                await self._moderated_round(r, study.rounds)
            scores = await self._exit_poll(study.rounds + 1)
            report = await write_report(self.llm, self.spec, self.personas, self.turns, scores, self.emit)
            self._update(status="done", report_md=report)
            await self.emit({"type": "status", "status": "done"})
        except Exception as e:  # any failure must end the study, never leave it hanging
            log.exception("study %s failed", self.study_id)
            error = str(e)[:500] if isinstance(e, LLMError) else "Unexpected error; see server logs."
            self._try_update(status="failed", error=error)
            await self.emit({"type": "status", "status": "failed", "error": error})
        finally:
            self._try_update(cost_usd=round(self.llm.cost_usd, 4))
            await self.emit({"type": "end"})

    def _try_update(self, **fields) -> None:
        try:
            self._update(**fields)
        except Exception:
            log.exception("could not update study %s", self.study_id)

    async def _ask(self, round_: int, question: str) -> None:
        await self._record(TurnRow(study_id=self.study_id, round=round_, kind="question", text=question))

    async def _answer(self, idx: int, round_: int, question: str, context: list[TurnRow]) -> TurnRow:
        p = self.personas[idx]
        await self.emit({"type": "turn_start", "round": round_, "persona": idx})

        async def on_delta(text: str):
            await self.emit({"type": "delta", "persona": idx, "text": text})

        content = transcript_blocks(context, self.personas) + [
            {"type": "text", "text": f"The moderator now asks you, {p.name}: {question}"}]
        text = await self.llm.stream_text(system=persona_system(p, self.spec),
                                          messages=[{"role": "user", "content": content}],
                                          effort="low", on_delta=on_delta)
        return TurnRow(study_id=self.study_id, round=round_, persona_idx=idx, kind="answer", text=text)

    async def _first_impressions(self) -> None:
        question = prompts.FIRST_IMPRESSIONS.format(product_name=self.spec.product_name)
        await self._ask(0, question)
        answers = await gather_all(self._answer(i, 0, question, []) for i in range(len(self.personas)))
        for turn in answers:
            await self._record(turn)

    async def _moderated_round(self, round_: int, total: int) -> None:
        roster = "\n".join(f"{i}: {p.name} — {p.segment}, {p.stance}" for i, p in enumerate(self.personas))
        system = prompts.MODERATOR.format(product_name=self.spec.product_name, summary=self.spec.summary,
                                          questions="\n".join(f"- {q}" for q in self.spec.research_questions),
                                          roster=roster)
        content = transcript_blocks(self.turns, self.personas) + [{"type": "text", "text": (
            f"This is round {round_} of {total}. Choose the next question and 2-5 panelists to answer it.")}]
        move = await self.llm.parse(ModeratorMove, system=system,
                                    messages=[{"role": "user", "content": content}], effort="medium")
        await self._ask(round_, move.question)
        for idx in pick(move.persona_indexes, len(self.personas)):
            await self._record(await self._answer(idx, round_, move.question, self.turns))

    async def _exit_poll(self, round_: int) -> list[PersonaScore]:
        question = prompts.EXIT_POLL.format(product_name=self.spec.product_name)

        async def poll(idx: int) -> PersonaScore:
            content = transcript_blocks(self.turns, self.personas) + [{"type": "text", "text": question}]
            return await self.llm.parse(PersonaScore, system=persona_system(self.personas[idx], self.spec),
                                        messages=[{"role": "user", "content": content}], effort="low")

        scores = await gather_all(poll(i) for i in range(len(self.personas)))
        for idx, score in enumerate(scores):
            await self._record(TurnRow(study_id=self.study_id, round=round_, persona_idx=idx, kind="score",
                                       text=score.quote, data_json=score.model_dump_json()))
        await self.emit({"type": "scores", "scores": [s.model_dump() for s in scores],
                         "stats": score_stats(self.personas, scores)})
        return scores


def pick(indexes: list[int], n: int, limit: int = 5) -> list[int]:
    """Valid, de-duplicated panelist indexes in the moderator's order; everyone if none are valid."""
    chosen = list(dict.fromkeys(i for i in indexes if 0 <= i < n))[:limit]
    return chosen or list(range(n))


async def gather_all(coros) -> list:
    """Like asyncio.gather, but the first failure cancels the rest (no spending after a failure)."""
    try:
        async with asyncio.TaskGroup() as tg:
            tasks = [tg.create_task(c) for c in coros]
    except ExceptionGroup as group:
        raise group.exceptions[0] from None
    return [t.result() for t in tasks]
