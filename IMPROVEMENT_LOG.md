# Improvement log

Written by `crossword/run.py`. Target: every persona solves 5 or 6 of 8 words.

| Round | News | sports_fan | entertainment_fan | current_affairs_fan | On target | Mix used (headline / sports / ent. / affairs) |
|---|---|---|---|---|---|---|
| 1 | 2026-12-22 | 2 (gave up) | 2 (gave up) | 5 | 1 of 3 | 2 / 2 / 2 / 2 |
| 2 | 2026-12-23 | 6 | 5 | 6 | 3 of 3 | 5 / 1 / 1 / 1 |
| 3 | 2026-12-24 | 6 | 5 | 5 | 3 of 3 | 5 / 1 / 1 / 1 |
| 4 | 2026-12-26 | 6 | 5 | 7 | 2 of 3 | 5 / 1 / 1 / 1 |
| 5 | 2026-12-27 | 6 | 5 | 6 | 3 of 3 | 5 / 1 / 1 / 1 |

## After round 1

**Diagnosis:** The sports and entertainment fans struggled significantly, solving only two clues each, largely due to overly obscure clues like 4A which lacked specific identifiers, and indirect geographical clues like 2D.

**What changed:**

- Mix 2/2/2/2 to 5/1/1/1
- Crossings: words a reader hadn't read about are solved 13% of the time when at least 40% of their letters are crossed, 3% otherwise. Used to choose the next grid
- Added L1.1: Clues for television shows or movies should feature specific, distinguishing details such as key cast members, character names, or unique milestones rather than broad thematic descriptions. (evidence: 4A)
- Added L1.2: When cluing geographical locations, avoid defining them through obscure biographical details of public figures, opting instead for major news events or well-known landmarks. (evidence: 2D)

## After round 2

**Diagnosis:** The current round was highly successful with all readers scoring within the target range of 5 to 6. However, readers struggled with whether to input first or last names for SHAH, and entertainment_fan missed AMJAD, suggesting a need for clearer guidance when cluing partial names.

**What changed:**

- Mix kept at 5/1/1/1
- Crossings: words a reader hadn't read about are solved 12% of the time when at least 40% of their letters are crossed, 1% otherwise. Used to choose the next grid
- Added L2.1: When cluing a person using only their first or last name, the clue should indicate which part of the name is expected to prevent readers from guessing the wrong part or full name. (evidence: 4D, 8A)

## After round 3

**Diagnosis:** The readers achieved the target scores, but YOUTUBE was missed because the clue focused on a niche creator rather than the household platform itself, while BENAPOLE was too obscure to be solved solely through a transient news event.

**What changed:**

- Mix kept at 5/1/1/1
- Crossings: words a reader hadn't read about are solved 12% of the time when at least 40% of their letters are crossed, 1% otherwise. Used to choose the next grid
- Added L3.1: When cluing household names or widely-known platforms, avoid centering the clue on niche creators or highly specific trivia, as this obscures the answer even for readers familiar with the topic. (evidence: 7A)
- Added L3.2: When cluing obscure proper nouns or specific locations, avoid relying solely on transient news events; instead, provide more descriptive, phonetic, or permanent geographical hints to help readers deduce the name. (evidence: 3D)

## After round 4

**Diagnosis:** The entertainment fan missed VOGUE because the clue referenced a future-dated January-February 2027 cover story, which readers likely found unfamiliar. Meanwhile, the current affairs fan scored slightly too high, easily guessing JINDAL due to the family's prominence in business and current affairs.

**What changed:**

- Mix kept at 5/1/1/1
- Crossings: words a reader hadn't read about are solved 20% of the time when at least 33% of their letters are crossed, 1% otherwise. Used to choose the next grid
- Added L4.1: When cluing a well-known publication, avoid referencing future-dated issues or pre-release cover stories, as readers may not yet be familiar with content that has not been officially distributed. (evidence: 1A)

## After round 5

**Diagnosis:** The current round's scores are perfectly balanced within the target range of 5 to 6 for all readers. However, the entertainment fan missed a prominent actress because the clue focused on a minor personal travel incident rather than her professional work.

**What changed:**

- Mix kept at 5/1/1/1
- Crossings: words a reader hadn't read about are solved 19% of the time when at least 33% of their letters are crossed, 1% otherwise. Used to choose the next grid
- Added L5.1: When cluing well-known public figures, avoid focusing on minor personal incidents, family travel, or private anecdotes, as these details are often missed even by dedicated fans of the topic. (evidence: 2D)
- Removed L4.1: This lesson is too narrow as it specifically targets future-dated issues of publications, which is a rare occurrence compared to general cluing challenges.

Player fingerprint: `0f0f44d68d16` (unchanged in every round)
