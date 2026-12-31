# Improvement log

Written by `crossword/run.py`. Target: every persona solves 5 or 6 of 8 words.

| Round | News | sports_fan | entertainment_fan | current_affairs_fan | On target | Mix used (headline / sports / ent. / affairs) |
|---|---|---|---|---|---|---|
| 1 | 2026-12-22 | 3 (gave up) | 4 (gave up) | 5 | 1 of 3 | 2 / 2 / 2 / 2 |
| 2 | 2026-12-23 | 5 (gave up) | 8 | 7 | 1 of 3 | 5 / 1 / 1 / 1 |
| 3 | 2026-12-24 | 7 | 5 | 6 | 2 of 3 | 4 / 2 / 1 / 1 |
| 4 | 2026-12-26 | 6 | 5 | 5 | 3 of 3 | 4 / 2 / 1 / 1 |
| 5 | 2026-12-27 | 6 | 5 | 6 | 3 of 3 | 4 / 2 / 1 / 1 |

## After round 1

**Diagnosis:** The sports and entertainment fans fell short of the target score because several clues required highly specific niche knowledge—such as technical AI model names, local venues, or obscure historical contract details—making them inaccessible to non-specialists.

**What changed:**

- Mix 2/2/2/2 to 5/1/1/1
- Added L1.1: Avoid basing clues for widely known brands or subjects on obscure historical trivia or specific financial figures, which can make an otherwise recognizable answer inaccessible to general readers. (evidence: 6D)
- Added L1.2: When cluing niche or topic-specific terms, provide broader contextual definitions or wordplay rather than relying solely on highly specific proper nouns or technical details. (evidence: 1A, 3D, 4D)

## After round 2

**Diagnosis:** The puzzle was too easy for the entertainment and current affairs fans because clues for article-specific words contained highly recognizable political and pop-culture references, allowing readers to solve them without having read the articles.

**What changed:**

- Mix 5/1/1/1 to 4/2/1/1
- Added L2.1: When cluing words restricted to topic-specific articles, avoid including highly prominent public figures or cross-disciplinary pop-culture references that make the answer easily guessable to readers who only read headlines. (evidence: 4D, 5A)

## After round 3

**Diagnosis:** The sports fan solved too many clues because headline clues like ARYAN and ADANI were too easy due to highly recognizable associations, while POORAN was missed by everyone because it relied on a future-dated sports event.

**What changed:**

- Mix kept at 4/2/1/1
- Added L3.1: Avoid cluing sports figures using future-dated events or speculative roster changes, as these details are not yet part of the common knowledge base even for sports fans. (evidence: 7A)
- Added L3.2: When cluing headline words, avoid using extremely famous parent-child relationships or highly recognizable political associations that make the answer trivial to deduce. (evidence: 3D, 6A)

## After round 4

**Diagnosis:** All readers scored within the target range of 5 to 6 this round, showing excellent balance. However, the clue for CHAWLA led to an incorrect first-name guess of PIYUSH because both names have six letters and the clue did not specify the surname.

**What changed:**

- Mix kept at 4/2/1/1
- Added L4.1: When cluing a person by their surname, ensure the clue contains indicators that specify the family name is required, particularly when their first name has the same length and could easily be guessed instead. (evidence: 8A)

## After round 5

**Diagnosis:** All readers achieved scores within the target range of 5 to 6. However, GHOSH was missed by the sports fan because the clue failed to specify that a surname was required (validating L4.1), and SUHANA was missed by the entertainment fan because it referenced an unreleased film.

**What changed:**

- Mix kept at 4/2/1/1
- Rejected by code (playbook is full): Avoid cluing creative professionals or public figures using upcoming, unreleased, or speculative projects, as these details are often not yet known even to dedicated fans of the topic.

Player fingerprint: `0f0f44d68d16` (unchanged in every round)
