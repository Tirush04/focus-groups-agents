from app.db import TurnRow
from app.highlights import find_highlights, locate
from app.schemas import Highlight, HighlightBatch
from tests.test_study import SPEC, persona


def answer(idx, text, round_=0):
    return TurnRow(study_id=1, round=round_, persona_idx=idx, kind="answer", text=text)


def hl(persona_idx, quote, kind="bad", label="Too pricey"):
    return Highlight(persona=persona_idx, kind=kind, label=label, quote=quote)


def test_locate_returns_the_original_words_despite_case_spacing_and_curly_quotes():
    text = "Honestly, I’d pay $5 but $12 is  too steep for me."
    assert locate("i'd pay $5 but $12 is too steep", text) == "I’d pay $5 but $12 is  too steep"
    assert locate('"$12 is too steep for me."', text) == "$12 is  too steep for me"


def test_locate_refuses_paraphrases_and_fragments():
    text = "Twelve bucks a month is steep on a stipend."
    assert locate("too expensive for students", text) is None
    assert locate("steep", text) is None  # one word proves nothing


async def test_only_quotes_found_in_that_panelists_words_survive(fake_llm):
    answers = [answer(0, "Twelve bucks a month is steep on a stipend."),
               answer(1, "I would love a free tier for students.")]
    batch = HighlightBatch(highlights=[
        hl(0, "twelve bucks a month is STEEP"),                            # real, different case
        hl(0, "it costs way too much money"),                              # invented
        hl(0, "free tier for students", kind="idea", label="Free tier"),   # real, but panelist 1 said it
        hl(1, "I would love a free tier for students", kind="idea", label="Free tier"),
        hl(7, "a quote from nobody at all"),                               # no such panelist
        hl(0, "Twelve bucks a month is steep"),                            # duplicate of the first
    ])
    llm = fake_llm({HighlightBatch: batch})
    out = await find_highlights(llm, SPEC, [persona(0), persona(1)], answers)
    assert [(h["persona"], h["kind"], h["quote"]) for h in out] == [
        (0, "bad", "Twelve bucks a month is steep"),
        (1, "idea", "I would love a free tier for students"),
    ]
    assert out[0]["round"] == 0 and out[0]["label"] == "Too pricey"


async def test_prompt_lists_each_answer_with_its_panelist_number(fake_llm):
    llm = fake_llm({HighlightBatch: HighlightBatch(highlights=[])})
    await find_highlights(llm, SPEC, [persona(0), persona(1)],
                          [answer(1, "I would love a free tier.", round_=2)])
    call = llm.calls[0]
    text = call["messages"][0]["content"][-1]["text"]
    assert "[1] P1" in text and "round 2" in text and "I would love a free tier." in text
    assert call["effort"] == "low"


def test_locate_matches_whole_words_only():
    assert locate("ice is too high", "The price is too high for me.") is None
    assert locate("price is too high", "The price is too high for me.") == "price is too high"


async def test_labels_are_capped_so_the_board_stays_tidy(fake_llm):
    long = "Price " + "really " * 30
    llm = fake_llm({HighlightBatch: HighlightBatch(highlights=[hl(0, "twelve bucks a month", label=long)])})
    out = await find_highlights(llm, SPEC, [persona(0)], [answer(0, "Twelve bucks a month is steep.")])
    assert len(out[0]["label"]) <= 40
