"""Runs one focus-group study: recruit -> first impressions -> moderated rounds -> exit poll -> report."""
import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC

from sqlmodel import Session, delete

from app import prompts
from app.db import PersonaRow, Study, TurnRow
from app.highlights import find_highlights
from app.llm import LLMError
from app.report import write_report
from app.schemas import ModeratorMove, Persona, PersonaScore, Review, StudySpec
from app.study import analyze_brief, generate_personas, persona_system, user_msg

log = logging.getLogger(__name__)
REVIEW_SECONDS = 60 * 60  # how long a study waits for a person before it is closed
Emit = Callable[[dict], Awaitable[None]]


class StudyRun:
    def __init__(self, study_id: int, llm, engine, emit: Emit):
        self.study_id, self.llm, self.engine, self.emit = study_id, llm, engine, emit
        self.spec: StudySpec | None = None
        self.personas: list[Persona] = []
        self.turns: list[TurnRow] = []  # the discussion so far (questions + answers)
        self._approved: asyncio.Future[Review] | None = None
        self._polled = 0
        self._hl_sent: set[int] = set()  # answer rows already sent to the highlighter
        self._hl_tasks: set[asyncio.Task] = set()

    def _update(self, **fields) -> Study:
        with Session(self.engine, expire_on_commit=False) as s:
            study = s.get(Study, self.study_id)
            study.sqlmodel_update(fields)
            s.add(study)
            s.commit()
            return study

    def _save(self, rows: list) -> None:
        with Session(self.engine, expire_on_commit=False) as s:
            s.add_all(rows)
            s.commit()

    @property
    def waiting(self) -> bool:
        return self._approved is not None and not self._approved.done()

    def approve(self, review: Review) -> bool:
        """Let the discussion start, with the person's edits. False if the study isn't waiting for that."""
        if not self.waiting:
            return False
        self._approved.set_result(review)
        return True

    async def _review(self) -> None:
        """Stop until a person has approved or edited the plan and the panel."""
        self._approved = asyncio.get_running_loop().create_future()
        self._update(status="review")
        await self.emit({"type": "status", "status": "review"})
        try:
            review = await asyncio.wait_for(self._approved, REVIEW_SECONDS)
        except TimeoutError:
            raise LLMError("The panel wasn't approved within an hour, so the study was closed.") from None
        self.spec = self.spec.model_copy(update=review.model_dump(exclude={"personas"}))
        self._save_personas(review.personas)
        size = len(self.personas)
        self._update(status="running", spec_json=self.spec.model_dump_json(), panel_size=size)
        await self.emit({"type": "spec", "spec": self.spec.model_dump()})
        await self.emit({"type": "personas", "personas": [p.model_dump() for p in self.personas]})
        await self.emit({"type": "status", "status": "running", "panel_size": size})

    def _save_personas(self, personas: list[Persona]) -> None:
        self.personas = personas
        with Session(self.engine) as s:
            s.exec(delete(PersonaRow).where(PersonaRow.study_id == self.study_id))
            s.add_all([PersonaRow(study_id=self.study_id, idx=i, data_json=p.model_dump_json())
                       for i, p in enumerate(personas)])
            s.commit()

    async def _discuss(self, *turns: TurnRow) -> None:
        """Persist and broadcast discussion turns, then the running cost."""
        self._save(list(turns))
        self.turns += turns
        for t in turns:
            await self.emit({"type": "turn", **t.out()})
        await self.emit({"type": "cost", "usd": round(self.llm.cost_usd, 4)})

    async def run(self, pdf: bytes | None) -> None:
        try:
            study = self._update(status="running")
            started = study.created_at if study.created_at.tzinfo else study.created_at.replace(tzinfo=UTC)
            await self.emit({"type": "status", "status": "running", "panel_size": study.panel_size,
                             "rounds": study.rounds, "started_ms": int(started.timestamp() * 1000)})
            self.spec = await analyze_brief(self.llm, study.brief, pdf)
            del pdf  # up to 10 MB; not needed for the rest of the run
            self._update(spec_json=self.spec.model_dump_json())
            await self.emit({"type": "spec", "spec": self.spec.model_dump()})

            await self._phase("panel")
            self._save_personas(await generate_personas(self.llm, self.spec, study.panel_size))
            await self.emit({"type": "personas", "personas": [p.model_dump() for p in self.personas]})

            await self._review()
            await self._first_impressions()
            for r in range(1, study.rounds + 1):
                await self._moderated_round(r, study.rounds)
            await self._phase("vote")
            scores = await self._exit_poll(study.rounds + 1)
            await self._phase("report")
            report = await write_report(self.llm, self.spec, self.personas, self.turns, scores, self.emit)
            self._update(status="done", report_md=report, cost_usd=round(self.llm.cost_usd, 4))
            await self.emit({"type": "status", "status": "done"})
        except Exception as e:  # any failure must end the study, never leave it hanging
            log.exception("study %s failed", self.study_id)
            error = str(e)[:500] if isinstance(e, LLMError) else "Unexpected error; see server logs."
            try:
                self._update(status="failed", error=error, cost_usd=round(self.llm.cost_usd, 4))
            except Exception:
                log.exception("could not mark study %s failed", self.study_id)
            await self.emit({"type": "status", "status": "failed", "error": error})
        finally:
            for task in list(self._hl_tasks):  # unfinished garnish must not outlive the study
                task.cancel()
            await asyncio.gather(*self._hl_tasks, return_exceptions=True)
            await self.emit({"type": "end"})

    async def _phase(self, name: str, **extra) -> None:
        await self.emit({"type": "phase", "phase": name, **extra})

    def _spawn_highlights(self) -> None:
        """Send answers not yet looked at to the highlighter, in the background."""
        batch = [t for t in self.turns if t.kind == "answer" and t.id not in self._hl_sent]
        if batch:
            self._hl_sent.update(t.id for t in batch)
            task = asyncio.create_task(self._highlights(batch))
            self._hl_tasks.add(task)
            task.add_done_callback(self._hl_tasks.discard)

    async def _highlights(self, batch: list[TurnRow]) -> None:
        try:
            items = await find_highlights(self.llm, self.spec, self.personas, batch)
        except Exception:  # a nice-to-have: never let it touch the study
            log.exception("highlights failed for study %s", self.study_id)
            return
        if items:
            self._save([TurnRow(study_id=self.study_id, round=i["round"], persona_idx=i["persona"],
                                kind="highlight", text=i["quote"],
                                data_json=json.dumps({"kind": i["kind"], "label": i["label"]})) for i in items])
            await self.emit({"type": "highlights", "items": items})

    def _question(self, round_: int, text: str, why: str | None = None) -> TurnRow:
        return TurnRow(study_id=self.study_id, round=round_, kind="question", text=text,
                       data_json=json.dumps({"why": why}) if why else None)

    async def _answer(self, idx: int, round_: int, question: str, context: list[TurnRow]) -> TurnRow:
        p = self.personas[idx]
        await self.emit({"type": "turn_start", "persona": idx})

        async def on_delta(text: str):
            await self.emit({"type": "delta", "persona": idx, "text": text})

        text = await self.llm.stream_text(
            system=persona_system(p, self.spec), effort="low", on_delta=on_delta,
            messages=[user_msg(context, self.personas, f"The moderator now asks you, {p.name}: {question}")])
        return TurnRow(study_id=self.study_id, round=round_, persona_idx=idx, kind="answer", text=text)

    async def _first_impressions(self) -> None:
        question = prompts.FIRST_IMPRESSIONS.format(product_name=self.spec.product_name)
        await self._phase("reactions")
        await self._discuss(self._question(0, question))
        total, finished = len(self.personas), 0

        async def react(i: int) -> None:  # blind to each other: every call gets an empty transcript
            nonlocal finished
            await self._discuss(await self._answer(i, 0, question, []))
            finished += 1
            if finished == total // 2:
                self._spawn_highlights()

        await gather_all(react(i) for i in range(total))
        self._spawn_highlights()

    async def _moderated_round(self, round_: int, total: int) -> None:
        roster = "\n".join(f"{i}: {p.name} — {p.segment}, {p.stance}" for i, p in enumerate(self.personas))
        system = prompts.MODERATOR.format(product_name=self.spec.product_name, summary=self.spec.summary,
                                          questions="\n".join(f"- {q}" for q in self.spec.research_questions),
                                          roster=roster)
        await self._phase("rounds", round=round_)  # on screen before the (slow) moderator call
        ask = f"This is round {round_} of {total}. Choose the next question and 2-5 panelists to answer it."
        move = await self.llm.parse(ModeratorMove, system=system, effort="medium",
                                    messages=[user_msg(self.turns, self.personas, ask)])
        await self._discuss(self._question(round_, move.question, move.rationale))
        for idx in pick(move.persona_indexes, len(self.personas)):
            await self._discuss(await self._answer(idx, round_, move.question, self.turns))
        self._spawn_highlights()

    async def _exit_poll(self, round_: int) -> list[PersonaScore]:
        question = prompts.EXIT_POLL.format(product_name=self.spec.product_name)
        if self.spec.is_free:
            question += prompts.FREE_EXIT_POLL

        async def poll(idx: int) -> PersonaScore:
            score = await self.llm.parse(PersonaScore, system=persona_system(self.personas[idx], self.spec),
                                         effort="low", messages=[user_msg(self.turns, self.personas, question)])
            self._polled += 1
            await self.emit({"type": "polled", "count": self._polled})
            return score

        scores = await gather_all(poll(i) for i in range(len(self.personas)))
        rows = [TurnRow(study_id=self.study_id, round=round_, persona_idx=i, kind="score", text=s.quote,
                        data_json=s.model_dump_json()) for i, s in enumerate(scores)]
        self._save(rows)
        await self.emit({"type": "scores", "scores": [r.out() for r in rows]})
        await self.emit({"type": "cost", "usd": round(self.llm.cost_usd, 4)})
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
