# News Crossword Agent

Two agents. The **creator** turns one day's news into a 9×9 crossword. The **player** solves it as three readers: a sports fan, an entertainment fan and a current affairs fan. After every round the creator changes itself, using only how the player played, aiming for each reader to solve 5 or 6 of the 8 words.

## How the creator learns

After each round, with no human step:

1. **The mix (code).** It counts how often each reader solves words found in a headline, in an article they read in full, or in an article they didn't read. It then picks the mix of word types with the best chance of putting every reader on 5 or 6, and only switches when the expected gain is worth it.
2. **The playbook (model).** It studies every clue next to every guess, and may add up to two clue-writing lessons or remove ones that aren't working. Code rejects a lesson that has no evidence from the round, or that names an answer from the puzzle.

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

Tests need no network or keys: `pip install -r requirements-dev.txt && pytest`

Indian news comes from [World News API](https://worldnewsapi.com).
