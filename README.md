# News Crossword Agent

[![CI](https://github.com/divyanshkulshrestha23/news-crossword-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/divyanshkulshrestha23/news-crossword-agent/actions/workflows/ci.yml)

[Play the puzzles](https://divyanshkulshrestha23.github.io/news-crossword-agent/) and watch how each reader did.

Two agents. The **creator** turns one day's news into a 9×9 crossword. The **player** solves it as three readers: a sports fan, an entertainment fan and a current affairs fan. After every round the creator changes itself, using only how the player played, aiming for each reader to solve 5 or 6 of the 8 words.

## How the creator learns

After each round, with no human step:

1. **The mix (code).** It counts how often each reader solves words found in a headline, in an article they read in full, or in an article they didn't read. It then picks the mix of word types with the best chance of putting every reader on 5 or 6, and only switches when the expected gain is worth it.
2. **What crossings do (code).** It works out from its own logs whether words with more crossed letters get solved more often, and from what share. It is not given a rule, and ignores crossings until the evidence is clear. It then builds many grids and uses the one predicted to put the most readers on 5 or 6.
3. **The playbook (model).** It studies every clue next to every guess, and may add up to two clue-writing lessons or remove ones that aren't working. Code rejects a lesson that has no evidence from the round, or that names an answer from the puzzle.

The untrained creator starts with an even mix and no lessons.

## Who does what

| Job | Done by | Why |
|---|---|---|
| Proposing words and clues, reviewing them, reflecting | Gemini Flash | Needs language and judgement |
| Checking each answer is really in the cited article | Code | A clue must be tied to that day's news |
| Sorting stories into topics | Gemini Flash | The news service often files them wrongly, and topics decide what each reader reads |
| Building the grid | Code (randomised search) | Language models are unreliable at grid geometry |
| Playing | Gemini Flash-Lite, temperature 0 | Fixed prompt; its fingerprint is logged every round |
| Give-up limits, crossing letters, scoring | Code | Rules must always hold |
| Keeping each reader to what it read | Code | The model knows far more than a sports fan does. A word the reader never saw today can only be worked out from crossing letters |

## Run it

Needs Python 3.10+, a Google Cloud project with Vertex AI, and a news API key.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export GOOGLE_CLOUD_PROJECT=your-project
export WORLD_NEWS_API_KEY=your-key   # Indian news; or GUARDIAN_API_KEY for the Guardian

python -m crossword.run train   # 5 rounds on 5 days of news
python -m crossword.run final   # 3 unseen days, trained creator against untrained
python check_puzzle.py puzzles/*.json
```

`python -m crossword.site` rebuilds the playable page in `docs/` from the saved puzzles. To replay one puzzle and see what each reader remembered and thought, run `python -m crossword.player runs/train/round-5.json`.

## Final results

The trained creator and an untrained one each made a puzzle for the same three unseen days, for the same player. Words solved by the sports, entertainment and current affairs fans:

| Creator | 30 Dec 2026 | 31 Dec 2026 | 1 Jan 2027 | Scores on 5 or 6 |
|---|---|---|---|---|
| Trained | 6, 5, 6 | 6, 5, 5 | 6, 6, 5 | 9 of 9 |
| Untrained | 4, 3, 3 | 3, 5, 5 | 4, 3, 3 | 2 of 9 |

This is only three puzzles each, so it is strong evidence, not proof. The trained puzzles are in [`puzzles/`](puzzles) and the untrained ones in [`runs/untrained/`](runs/untrained).

## Training results

Words solved out of 8. The goal is 5 or 6 for every reader. Full detail is in [IMPROVEMENT_LOG.md](IMPROVEMENT_LOG.md).

| Round | Sports fan | Entertainment fan | Current affairs fan | On target |
|---|---|---|---|---|
| 1 | 2 | 2 | 5 | 1 of 3 |
| 2 | 6 | 5 | 6 | 3 of 3 |
| 3 | 6 | 5 | 5 | 3 of 3 |
| 4 | 6 | 5 | 7 | 2 of 3 |
| 5 | 6 | 5 | 6 | 3 of 3 |

After round 1 it moved from 2 headline words to 5. By round 4 it had also worked out that a word a reader never read about is almost never solved unless a third of its letters are crossed. That is the player's real rule, which the creator is never told.

Each round uses a different day's news, so the final results above are the fairer test.

`python -m experiments.simulate` tests the learning in a simulated world, without any API calls.

Tests need no network or keys: `pip install -r requirements-dev.txt && pytest`

Indian news comes from [World News API](https://worldnewsapi.com).
