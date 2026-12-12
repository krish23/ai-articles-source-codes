# Measured outcomes

281 workflows: 280 forced process exits and restarts + 1 clean control. 10 matched synthetic tickets per crash-point × scenario × policy cell. 1424 completed genuine model generations. 0 empty outputs, 0 false suppressions.

## Outcome by ticket change

Each shown arm has 20 workflows, pooling 10 from each of the two crash points.

| Scenario | Arm | Current accepted | Stale/ineligible accepted | Intended suppressions | Stale attempts rejected |
|---|---|---:|---:|---:|---:|
| No ticket change | Blind | 20/20 | 0/20 | 0/20 | 0/20 |
| No ticket change | Revision-aware + atomic | 20/20 | 0/20 | 0/20 | 0/20 |
| No ticket change | Guarded forced fresh | 20/20 | 0/20 | 0/20 | 0/20 |
| Harmless metadata only | Blind | 20/20 | 0/20 | 0/20 | 0/20 |
| Harmless metadata only | Revision-aware + atomic | 20/20 | 0/20 | 0/20 | 0/20 |
| New customer message before restart | Blind | 0/20 | 20/20 | 0/20 | 0/20 |
| New customer message before restart | Revision-aware + atomic | 20/20 | 0/20 | 0/20 | 0/20 |
| Closed before restart | Blind | 0/20 | 20/20 | 0/20 | 0/20 |
| Closed before restart | Revision-aware + atomic | 0/20 | 0/20 | 20/20 | 0/20 |
| Reassigned before restart | Blind | 0/20 | 20/20 | 0/20 | 0/20 |
| Reassigned before restart | Revision-aware + atomic | 0/20 | 0/20 | 20/20 | 0/20 |
| New customer message after final read | Blind | 0/20 | 20/20 | 0/20 | 0/20 |
| New customer message after final read | Revision-aware + atomic | 20/20 | 0/20 | 0/20 | 20/20 |
| New customer message after final read | Final read only | 0/20 | 20/20 | 0/20 | 0/20 |

A guarded race can have one rejected stale attempt and one subsequently accepted current proposal in the same workflow.

## Generation counts by crash point

Figures are sums over the matched tickets in that cell. The output-token counts are in summary.json; these are not provider charges.

| Scenario | Policy | Crash point | Trials | Initial generation calls | Restart calls against r1 | Restart calls against r2 | Total |
|---|---|---|---:|---:|---:|---:|---:|
| No ticket change | Blind | Draft returned, not saved | 10 | 30 | 20 | 0 | 50 |
| No ticket change | Blind | Final review saved | 10 | 40 | 0 | 0 | 40 |
| No ticket change | Revision-aware + atomic | Draft returned, not saved | 10 | 30 | 20 | 0 | 50 |
| No ticket change | Revision-aware + atomic | Final review saved | 10 | 40 | 0 | 0 | 40 |
| No ticket change | Guarded forced fresh | Draft returned, not saved | 10 | 30 | 40 | 0 | 70 |
| No ticket change | Guarded forced fresh | Final review saved | 10 | 40 | 40 | 0 | 80 |
| Harmless metadata only | Blind | Draft returned, not saved | 10 | 30 | 20 | 0 | 50 |
| Harmless metadata only | Blind | Final review saved | 10 | 40 | 0 | 0 | 40 |
| Harmless metadata only | Revision-aware + atomic | Draft returned, not saved | 10 | 30 | 20 | 0 | 50 |
| Harmless metadata only | Revision-aware + atomic | Final review saved | 10 | 40 | 0 | 0 | 40 |
| New customer message before restart | Blind | Draft returned, not saved | 10 | 30 | 20 | 0 | 50 |
| New customer message before restart | Blind | Final review saved | 10 | 40 | 0 | 0 | 40 |
| New customer message before restart | Revision-aware + atomic | Draft returned, not saved | 10 | 30 | 0 | 40 | 70 |
| New customer message before restart | Revision-aware + atomic | Final review saved | 10 | 40 | 0 | 40 | 80 |
| Closed before restart | Blind | Draft returned, not saved | 10 | 30 | 20 | 0 | 50 |
| Closed before restart | Blind | Final review saved | 10 | 40 | 0 | 0 | 40 |
| Closed before restart | Revision-aware + atomic | Draft returned, not saved | 10 | 30 | 0 | 0 | 30 |
| Closed before restart | Revision-aware + atomic | Final review saved | 10 | 40 | 0 | 0 | 40 |
| Reassigned before restart | Blind | Draft returned, not saved | 10 | 30 | 20 | 0 | 50 |
| Reassigned before restart | Blind | Final review saved | 10 | 40 | 0 | 0 | 40 |
| Reassigned before restart | Revision-aware + atomic | Draft returned, not saved | 10 | 30 | 0 | 0 | 30 |
| Reassigned before restart | Revision-aware + atomic | Final review saved | 10 | 40 | 0 | 0 | 40 |
| New customer message after final read | Blind | Draft returned, not saved | 10 | 30 | 20 | 0 | 50 |
| New customer message after final read | Blind | Final review saved | 10 | 40 | 0 | 0 | 40 |
| New customer message after final read | Revision-aware + atomic | Draft returned, not saved | 10 | 30 | 20 | 40 | 90 |
| New customer message after final read | Revision-aware + atomic | Final review saved | 10 | 40 | 0 | 40 | 80 |
| New customer message after final read | Final read only | Draft returned, not saved | 10 | 30 | 20 | 0 | 50 |
| New customer message after final read | Final read only | Final review saved | 10 | 40 | 0 | 0 | 40 |

## Useful checks

- Actual completed generations by stage: draft 441, review 301, specialist 341, triage 341.
- The fixture moved from shipping-status to address-correction. On the new-message case, the raw draft text hash differed in 20/20 matched comparisons across both crash points. This is not evidence of semantic correctness; the accepted route is fixture-derived.
- Equal-safety unchanged controls (again, experimental counts, not billing):
  - Draft returned, not saved: guarded checkpoint reuse used 20 post-restart calls; guarded forced-fresh used 40 post-restart calls in 10 trials each. Both accepted 10/10 current proposals.
  - Final review saved: guarded checkpoint reuse used 0 post-restart calls; guarded forced-fresh used 40 post-restart calls in 10 trials each. Both accepted 10/10 current proposals.
