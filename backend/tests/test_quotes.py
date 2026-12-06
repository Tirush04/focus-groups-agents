from app.quotes import check_quotes

SAID = [("Ana", "Honestly, I’d pay $5 a month but twelve is too much for me."), ("Ben", "I don't need one more app.")]


def check(report):
    return [(q["quote"], q["said_by"]) for q in check_quotes(report, SAID)]


def test_finds_who_really_said_each_quote():
    assert check('Ana: *"I\'d pay $5 a month"* and Ana “don\'t need one more app.”') == [
        ("I'd pay $5 a month", "Ana"), ("don't need one more app.", "Ben")]


def test_flags_invented_quotes_and_quotes_stitched_across_people():
    assert check('"I would happily pay twenty dollars"') == [("I would happily pay twenty dollars", None)]
    assert check('"twelve is too much for me. I don\'t need one more app"')[0][1] is None
    assert check('"I\'d pay $5 a month ... need one more app"')[0][1] is None


def test_shortened_quotes_count_and_short_phrases_are_ignored():
    assert check('"I\'d pay $5 a month ... too much for me"')[0][1] == "Ana"
    assert check('the "one more app" problem') == []
    assert check('"don\'t need one more app" then "don\'t need one more app"') == [("don't need one more app", "Ben")]


def test_quote_marks_inside_a_quote_do_not_matter():
    said = [("Dan", 'No words like "food pantry" on my screen.')]
    assert check_quotes("\"words like 'food pantry' on my screen\"", said)[0]["said_by"] == "Dan"
