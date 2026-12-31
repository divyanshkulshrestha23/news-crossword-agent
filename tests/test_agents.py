import json

import pytest

from check_puzzle import check
from crossword import learn, player, run, site
from crossword.creator import GROUPS, State, Word, create, gives_away, problem, review
from crossword.news import Article
from crossword.player import PERSONAS, play
from crossword.predict import Rates, cells, grid_chances
from tests.sim import SimLLM, articles

DAY = "2026-12-22"
KNOWS = {"headline": 0.9, "own_article": 0.8, "other_article": 0.1}
SPORT = Article("a", "India win the final Test", "sports", "sport", "https://x", DAY, "Kohli hit a century at Lord's.")
FILM = Article("b", "Space film breaks records", "entertainment", "film", "https://y", DAY, "The director was thrilled.")


# --- creator ---

@pytest.mark.parametrize("answer, clue, group, article, expected", [
    ("INDIA", "Winners of the final match", "headline", SPORT, None),
    ("KOHLI", "He reached three figures", "headline", SPORT, "answer is not in the headline"),
    ("KOHLI", "He reached three figures", "sports", SPORT, None),
    ("BUMRAH", "Fast bowler", "sports", SPORT, "answer is not in the article"),
    ("FINAL", "The last one", "sports", SPORT, "answer is not in the article"),
    ("DIRECTOR", "Thrilled film-maker", "sports", FILM, "article is from another topic"),
    ("INDIA", "Indian side's nation", "headline", SPORT, "clue is empty or gives the answer away"),
    ("AT", "Preposition", "headline", SPORT, "not a single word of 3 to 9 letters"),
    ("INDIA", "Winners", "headline", None, "no such article"),
])
def test_proposed_words_are_checked_against_the_news(answer, clue, group, article, expected):
    assert problem(answer, clue, group, article, [SPORT, FILM]) == expected


def test_article_words_may_not_be_in_any_headline():
    a = Article("c", "Cup drama", "sports", "sport", "https://z", DAY, "The film crew cheered.")
    assert "headline" in problem("FILM", "It rolled at the ground", "sports", a, [a, FILM])


def test_giveaway_clues():
    assert gives_away("Won by the winners", "WINNER")
    assert gives_away("A re-elect ion day", "ELECTION")  # hidden across a space, as check_puzzle.py sees it
    assert not gives_away("Two-minute film preview", "TRAILER")


def test_create_meets_the_mix_and_the_checker():
    state = State(mix={"headline": 4, "sports": 2, "entertainment": 1, "current_affairs": 1})
    grid, words = create(SimLLM(KNOWS), state, articles(DAY))
    assert len(grid) == 9 and {g: sum(w["group"] == g for w in words) for g in GROUPS} == state.mix


# --- player ---

def two_words():
    return [{"id": "1A", "direction": "across", "row": 1, "col": 1, "answer": "CAT", "clue": "Pet"},
            {"id": "1D", "direction": "down", "row": 1, "col": 1, "answer": "COW", "clue": "Farm animal"},
            {"id": "2D", "direction": "down", "row": 1, "col": 3, "answer": "TEN", "clue": "Number"}]


def scripted(moves, prompts=None):
    moves = iter(moves)

    def llm(purpose, prompt, schema):
        if purpose == "read":
            return {"articles": []}
        if prompts is not None:
            prompts.append(prompt)
        word, guess = next(moves)
        return {"guesses": [{"number": word, "guess": guess, "sure": 5}]}
    return llm


READ = [Article("r", "Cat cow ten pig", "other", "x", "https://r", DAY, "")]


def test_crossing_letters_appear_and_answers_never_do():
    prompts = []
    result = play(scripted([("1A", "cat"), ("1D", "COW"), ("2D", "TEN")], prompts), PERSONAS[0], two_words(), READ)
    assert result == {"persona": "sports_fan", "gave_up": False, "words_solved": 3, "attempts": [
        {"word": "1A", "guess": "CAT"}, {"word": "1D", "guess": "COW"}, {"word": "2D", "guess": "TEN"}]}
    assert "1D: Farm animal (3 letters) C__" in prompts[1]
    assert not any(w in p for p in prompts for w in ("CAT", "COW", "TEN"))


def test_gives_up_at_the_limit_and_bad_guesses_count_as_misses():
    moves = [("1A", "HORSE"), ("2D", "CATS"), ("2D", "")]  # wrong length twice, no idea
    result = play(scripted(moves), PERSONAS[0], two_words(), READ)
    assert result["gave_up"] and [a["guess"] for a in result["attempts"]] == ["", "", ""]


def test_a_word_is_retried_only_after_new_letters():
    prompts = []
    moves = [("1D", "PIG"), ("1A", "CAT"), ("1D", "COW"), ("2D", "")]
    result = play(scripted(moves, prompts), PERSONAS[2], two_words(), READ)
    assert "1D:" not in prompts[1]  # nothing new to go on yet
    assert "1D: Farm animal (3 letters) C__ [already wrong: PIG]" in prompts[2]
    assert result["words_solved"] == 2 and not result["gave_up"]


def test_each_persona_reads_only_its_own_topic_in_full():
    for persona in PERSONAS:
        llm = SimLLM(KNOWS)
        player.read(llm, persona, [SPORT, FILM])
        text = " ".join(p for _, p in llm.prompts)
        assert ("century at Lord's" in text) == (persona.topic == "sports")


# --- learning ---

def played(*groups):
    """Observations from (kind, share of letters crossed, solved, how many), the same for every persona."""
    return tuple({"round": 1, "persona": p.name, "kind": k, "crossed": c, "solved": i < solved}
                 for p in PERSONAS for k, c, solved, n in groups for i in range(n))


def test_mix_follows_the_evidence():
    even = State().mix
    hard, easy = (learn.best_mix(Rates(played(("headline", 0.2, h, 40), ("own_article", 0.2, own, 40),
                                              ("other_article", 0.2, other, 40))), even)
                  for h, own, other in ((36, 32, 2), (39, 38, 28)))
    assert sum(hard.values()) == sum(easy.values()) == 8
    assert hard["headline"] > easy["headline"]
    assert all(hard[g] >= 1 and easy[g] >= 1 for g in GROUPS[1:])


def test_mix_is_kept_when_the_gain_is_too_small():
    assert learn.best_mix(Rates(()), State().mix) == State().mix


def test_crossings_are_used_only_when_the_evidence_is_clear():
    clear = Rates(played(("other_article", 0.2, 0, 4), ("other_article", 0.4, 3, 4)))
    assert 0.25 <= clear.cut <= 0.4
    assert clear.rate("sports_fan", "other_article", 0.4) > 0.5 > clear.rate("sports_fan", "other_article", 0.2)
    assert Rates(played(("other_article", 0.2, 2, 4), ("other_article", 0.4, 2, 4))).cut is None


def test_the_grid_chosen_is_the_one_predicted_to_be_on_target():
    seen = played(("headline", 0.2, 10, 10), ("own_article", 0.2, 8, 10), ("other_article", 0.1, 0, 10),
                  ("other_article", 0.5, 9, 10))
    mix = {"headline": 4, "sports": 2, "entertainment": 1, "current_affairs": 1}

    def chance(state_seen, seed):
        _, words = create(SimLLM(KNOWS), State(mix=mix, seen=state_seen), articles(DAY), seed=seed)
        return sum(grid_chances(Rates(seen), [(w["group"], cells(w)) for w in words]).values())
    pairs = [(chance(seen, s), chance((), s)) for s in range(3)]
    assert all(a >= b for a, b in pairs) and sum(a for a, _ in pairs) > sum(b for _, b in pairs)


def test_lessons_need_evidence_and_may_not_name_answers():
    words = [{"id": "1A", "answer": "CAT", "clue": "Pet", "group": "headline", "direction": "across", "row": 1, "col": 1}]
    plays = [{"persona": p.name, "attempts": [], "gave_up": False, "words_solved": 0} for p in PERSONAS]
    old = {"id": "L1.1", "lesson": "Old", "evidence": ["1A"], "added_round": 1}

    def llm(purpose, prompt, schema):
        return {"diagnosis": "d", "remove": [{"id": "L1.1", "reason": "no help"}, {"id": "nope", "reason": "x"}],
                "add": llm.add}
    llm.add = [{"lesson": "Always clue the cat", "word_ids": ["1A"]}, {"lesson": "Be vivid", "word_ids": ["7D"]}]
    playbook, changes = learn.reflect(llm, State(playbook=(old,)), 2, words, plays, [])
    assert playbook == () and len(changes["rejected"]) == 2 and [r["id"] for r in changes["removed"]] == ["L1.1"]
    llm.add = [{"lesson": "Be vivid", "word_ids": ["1A"]}]
    playbook, _ = learn.reflect(llm, State(), 2, words, plays, [])
    assert playbook[0]["id"] == "L2.1"


def test_lessons_reach_the_next_puzzle():
    llm = SimLLM(KNOWS)
    create(llm, State(playbook=({"id": "L1.1", "lesson": "Name the role", "evidence": [], "added_round": 1},)), articles(DAY))
    assert any("- Name the role" in p for purpose, p in llm.prompts if purpose == "write")


# --- the whole loop ---

def test_train_then_final_writes_valid_files(tmp_path):
    llm = SimLLM(KNOWS)
    state = run.train(llm, load=articles, root=tmp_path)
    log = json.loads((tmp_path / "runs/improvement-log.json").read_text())
    assert [e["round"] for e in log] == [1, 2, 3, 4, 5]
    assert len({e["player_fingerprint"] for e in log}) == 1
    assert log[0]["mix_used"] == State().mix and log[-1]["mix_next"] == state.mix
    assert State.from_json(state.to_json()) == state
    assert "unchanged in every round" in (tmp_path / "IMPROVEMENT_LOG.md").read_text()
    results = run.final(llm, load=articles, root=tmp_path)
    for i in (1, 2, 3):
        puzzle = json.loads((tmp_path / f"puzzles/final-{i}.json").read_text())
        assert check(puzzle) == [] and puzzle["puzzle_id"] == f"final-{i}"
        assert "group" not in puzzle["words"][0]
    assert results["trained"]["out_of"] == results["untrained"]["out_of"] == 9
    page = site.build(tmp_path).read_text()
    assert "/*DATA*/" not in page and all(f'"final-{i}"' in page for i in (1, 2, 3)) and '"first": 0' in page


def test_player_never_receives_an_answer_or_the_playbook(tmp_path):
    llm = SimLLM(KNOWS)
    run.train(llm, load=articles, root=tmp_path, days=["2026-12-22", "2026-12-23"])
    plays = [p for purpose, p in llm.prompts if purpose in ("read", "play")]
    assert plays and not any("->" in p or "Name the person's role" in p for p in plays)


@pytest.mark.parametrize("said, shown, expected", [
    ("Virat Kohli", "_____", "KOHLI"), ("kohli", "K____", "KOHLI"), ("Kohli", "B____", ""),
    ("New York", "_______", "NEWYORK"), ("Kohli", "______", ""), ("", "___", ""),
])
def test_a_guess_is_written_as_it_fits_the_boxes(said, shown, expected):
    assert player.fit(said, shown) == expected


def test_the_surest_guess_that_fits_is_written():
    def llm(purpose, prompt, schema):
        if purpose == "read":
            return {"articles": []}
        return {"guesses": [{"number": "1A", "guess": "", "sure": 0}, {"number": "1D", "guess": "HORSE", "sure": 10},
                            {"number": "2D", "guess": "TEN", "sure": 7}]}
    result = play(llm, PERSONAS[0], two_words(), READ)
    assert result["attempts"][0] == {"word": "2D", "guess": "TEN"} and result["words_solved"] == 1


def test_clue_numbers_are_read_loosely_but_never_dropped_silently():
    assert [player.clue_number(x) for x in ("2D", "2d", "2D: Pop star", " 11 A.", "Pop star")] == ["2D", "2D", "2D", "11A", ""]
    with pytest.raises(RuntimeError, match="No clue numbers"):
        play(scripted([("Pet", "CAT")]), PERSONAS[0], two_words(), READ)


def test_a_persona_only_knows_what_it_read_until_letters_help():
    words = [{"id": "1A", "direction": "across", "row": 1, "col": 1, "answer": "EMERY", "clue": "Villa manager"},
             {"id": "1D", "direction": "down", "row": 1, "col": 1, "answer": "EAGLE", "clue": "Bird"},
             {"id": "2D", "direction": "down", "row": 1, "col": 5, "answer": "YACHT", "clue": "Boat"}]
    guesses = [{"number": w["id"], "guess": w["answer"], "sure": 9} for w in words]

    def llm(purpose, prompt, schema):
        if purpose == "read":
            return {"articles": [{"headline": "h", "points": ["Unai Emery's side won"]}] if "Villa report" in prompt else []}
        return {"guesses": [g for g in guesses if g["number"] in schema["properties"]["guesses"]["items"]["properties"]["number"]["enum"]]}
    story = [Article("v", "Big win", "sports", "sport", "https://v", DAY, "Villa report")]
    solved = {p.name: play(llm, p, words, story)["words_solved"] for p in PERSONAS}
    assert solved == {"sports_fan": 1, "entertainment_fan": 0, "current_affairs_fan": 0}
    assert player.can_know("EMERY", "E___Y", set()) and not player.can_know("EMERY", "E____", set())


def test_reviewer_sees_the_whole_story_and_drops_wrong_or_vague_clues():
    prompts = []
    words = [Word(a, "A clue", "sports", SPORT) for a in ("ONE", "TWO", "THREE", "FOUR")]

    def llm(purpose, prompt, schema):
        prompts.append(prompt)
        ok = {"true": True, "clear": True, "whole": True, "fun": 4}
        return {"reviews": [{"number": 0, **ok}, {"number": 1, **ok, "true": False},
                            {"number": 2, **ok, "clear": False}, {"number": 3, **ok, "whole": False}]}
    assert [w.answer for w in review(llm, words)] == ["ONE"]
    assert "Kohli hit a century" in prompts[0] and f"Today is {DAY}" in prompts[0]
