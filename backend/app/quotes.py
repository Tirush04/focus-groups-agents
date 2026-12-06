"""Checks, in plain code, that the report's quotes were really said."""
import re

from app.highlights import locate


def check_quotes(report: str, said: list[tuple[str, str]]) -> list[dict]:
    """Each quote of 4+ words in the report, with whoever said it word for word (None = nobody did)."""
    plain = report.replace("“", '"').replace("”", '"').replace("*", "")
    # A quote inside a quote changes its marks ("x" -> 'x'), so compare with all marks alike.
    said = [(name, re.sub("[\"“”]", "'", text)) for name, text in said]
    quotes = dict.fromkeys(q.strip() for q in re.findall(r'"([^"\n]+)"', plain) if len(q.split()) >= 4)

    def speaker(quote: str) -> str | None:
        parts = [p for p in re.split(r"\.\.\.|…", quote) if p.strip()]
        return next((name for name, text in said if all(locate(p, text) for p in parts)), None)

    return [{"quote": q, "said_by": speaker(q)} for q in quotes]
