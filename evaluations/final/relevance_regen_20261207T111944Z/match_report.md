# Relevance regeneration (20261207T111944Z)

Frozen commit `e810f93`, snapshot `96dfbabb4837`, qwen3:8b `500a1f067a9f`, Ollama 0.40.18. Original run `20261128T100314Z` (lost).

**21/21 items matched** (21 with every shown field identical); 70 plans in `relevance_key.json`.

| config | rows | status | fallbacks | seconds |
|---|---:|---|---:|---:|
| A | 21 | {'infeasible': 3, 'ok': 16, 'rejected_incomplete': 2} | 0 | 1312.4 |
| B | 21 | {'infeasible': 4, 'ok': 17} | 0 | 1957.9 |
| C | 21 | {'infeasible': 4, 'ok': 17} | 0 | 1609.3 |
| C-noKG | 21 | {'infeasible': 4, 'ok': 17} | 0 | 1602.4 |

| item | category | result | packet / regen / matched | A | B | C | C-noKG | reasons / warnings |
|---|---|---|---|---|---|---|---|---|
| hriday-026 | accessibility | matched | 3 / 3 / 3 | P3,P2,P1 | P3,P2,P1 | P3,P2,P1 | P3,P2,P1 |  |
| hriday-024 | conflicting_prefs | matched | 3 / 3 / 3 | P1,P2,P3 | P1,P2,P3 | P1,P2,P3 | P1,P2,P3 |  |
| hriday-018 | multi_stop | matched | 3 / 3 / 3 | P3,P1,P2 | P3,P1,P2 | P3,P1,P2 | P3,P1,P2 |  |
| hriday-030 | priority_tradeoff | matched | 4 / 4 / 4 | P3,P1,P4 | P3,P1,P2 | P3,P1,P2 | P3,P1,P2 |  |
| hriday-010 | rural | matched | 5 / 5 / 5 | P4,P1,P5 | P1,P3,P2 | P1,P3,P2 | P1,P3,P2 |  |
| hriday-014 | sparse_charging | matched | 3 / 3 / 3 | P2,P3,P1 | infeasible | infeasible | infeasible |  |
| hriday-002 | urban | matched | 3 / 3 / 3 | P1,P2,P3 | P1,P2,P3 | P1,P2,P3 | P1,P2,P3 |  |
| hriday-027 | accessibility | matched | 3 / 3 / 3 | rejected_incomplete | P2,P1,P3 | P2,P1,P3 | P2,P1,P3 |  |
| hriday-017 | multi_stop | matched | 6 / 6 / 6 | P4,P1,P2 | P6,P5,P3 | P6,P5,P3 | P6,P5,P3 |  |
| hriday-029 | priority_tradeoff | matched | 3 / 3 / 3 | P2,P1,P3 | P2,P1,P3 | P2,P1,P3 | P2,P1,P3 |  |
| hriday-008 | rural | matched | 3 / 3 / 3 | P1,P2,P3 | P1,P2,P3 | P1,P2,P3 | P1,P2,P3 |  |
| ian-012 | sparse_charging | matched | 3 / 3 / 3 | P3,P1,P2 | P3,P1,P2 | P3,P1,P2 | P3,P1,P2 |  |
| hriday-004 | urban | matched | 3 / 3 / 3 | P2,P3,P1 | P2,P3,P1 | P2,P3,P1 | P2,P3,P1 |  |
| hriday-028 | accessibility | matched | 3 / 3 / 3 | P1,P2,P3 | P1,P2,P3 | P1,P2,P3 | P1,P2,P3 |  |
| ian-018 | multi_stop | matched | 4 / 4 / 4 | P2,P1,P3 | P2,P3,P4 | P2,P3,P4 | P2,P3,P4 |  |
| hriday-009 | rural | matched | 3 / 3 / 3 | P2,P1,P3 | P2,P1,P3 | P2,P1,P3 | P2,P1,P3 |  |
| hriday-015 | multi_stop | matched | 3 / 3 / 3 | rejected_incomplete | P3,P1,P2 | P3,P1,P2 | P3,P1,P2 |  |
| hriday-006 | rural | matched | 2 / 2 / 2 | P2,P1 | P2,P1 | P2,P1 | P2,P1 |  |
| hriday-016 | multi_stop | matched | 3 / 3 / 3 | P3,P1,P2 | P1,P3,P2 | P1,P3,P2 | P1,P3,P2 |  |
| ian-009 | rural | matched | 3 / 3 / 3 | P3,P1,P2 | P3,P1,P2 | P3,P1,P2 | P3,P1,P2 |  |
| ian-006 | rural | matched | 4 / 4 / 4 | P4,P3,P2 | P4,P3,P1 | P4,P3,P1 | P4,P3,P1 |  |
