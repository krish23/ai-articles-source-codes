"""Create a human-readable report from measured trial CSV and raw verifier logs."""
from collections import Counter
import argparse
import csv
import json
from pathlib import Path

SCENARIOS=(
    ("unchanged","No ticket change"), ("metadata","Harmless metadata only"),
    ("new_message","New customer message before restart"), ("closed","Closed before restart"),
    ("reassigned","Reassigned before restart"), ("race","New customer message after final read"),
)
BOUNDARIES=(("draft_before_save","Draft returned, not saved"),("review_after_save","Final review saved"))
POLICIES={"blind":"Blind", "guarded":"Revision-aware + atomic", "read_only":"Final read only", "safe_fresh":"Guarded forced fresh"}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("evidence_dir",type=Path)
    args=p.parse_args()
    folder=args.evidence_dir
    with (folder/"trials.csv").open() as f:
        rows=list(csv.DictReader(f))
    results=json.loads((folder/"summary.json").read_text())
    t=results["totals"]
    n=results["repeats_per_cell"]

    def take(s,policy,boundary=None):
        return [r for r in rows if r["scenario"]==s and r["policy"]==policy and r["boundary"]!="none"
                and (not boundary or r["boundary"]==boundary)]

    def count(rs,k):
        return sum(int(r[k]) for r in rs)

    out=["# Measured outcomes","",
         f"{results['total_workflows']} workflows: {results['crashed_app_processes']} forced process exits and restarts + "
         f"{results['no_crash_controls']} clean control. {n} matched synthetic ticket{"" if n==1 else "s"} per crash-point × scenario × policy cell. "
         f"{t['completed_generations']} completed genuine model generations. "
         f"{t['empty_model_outputs']} empty outputs, {t['false_suppressions']} false suppressions.",
         "",
         "## Outcome by ticket change",
         "",
         f"Each shown arm has {2*n} workflows, pooling {n} from each of the two crash points.",
         "",
         "| Scenario | Arm | Current accepted | Stale/ineligible accepted | Intended suppressions | Stale attempts rejected |",
         "|---|---|---:|---:|---:|---:|"]
    for s,label in SCENARIOS:
        for policy in ("blind","guarded","read_only","safe_fresh"):
            rr=take(s,policy)
            if rr:
                out.append(f"| {label} | {POLICIES[policy]} | "
                           + " | ".join(f"{count(rr,k)}/{len(rr)}" for k in
                              ("current_eligible_deliveries","stale_or_ineligible_deliveries",
                               "intended_suppressions","rejected_at_destination"))+" |")
    out.extend(["","A guarded race can have one rejected stale attempt and one subsequently accepted current proposal in the same workflow.",
                "", "## Generation counts by crash point", "",
                "Figures are sums over the matched tickets in that cell. The output-token counts are in summary.json; these are not provider charges.",
                "", "| Scenario | Policy | Crash point | Trials | Initial generation calls | Restart calls against r1 | Restart calls against r2 | Total |",
                "|---|---|---|---:|---:|---:|---:|---:|"])
    for s,label in SCENARIOS:
        for policy in ("blind","guarded","read_only","safe_fresh"):
            for b,bt in BOUNDARIES:
                rr=take(s,policy,b)
                if rr:
                    out.append(f"| {label} | {POLICIES[policy]} | {bt} | {len(rr)} | "
                               +" | ".join(str(count(rr,k)) for k in ("model_calls_initial",
                                 "restart_old_revision_calls", "restart_new_revision_calls", "completed_generations"))+" |")

    with (folder/"audit-worker.jsonl").open() as f:
        stages=Counter(e["stage"] for e in map(json.loads,f) if e["event"]=="model_completed")
    assert sum(stages.values())==t["completed_generations"]

    with (folder/"audit-app.jsonl").open() as f:
        proposals={}
        for e in map(json.loads,f):
            if e["event"]=="proposal" and e["scenario"]=="new_message":
                positions=e["trial"].split("-")
                proposals[(positions[0],e["boundary"],e["policy"])]=e["product_hashes"]["draft"]
    total=len(proposals)//2
    changed=sum(fp!=proposals[(seed,b,"guarded")] for (seed,b,p),fp in proposals.items() if p=="blind")
    assert total==n*2

    guarded={b:take("unchanged","guarded",b) for b,_ in BOUNDARIES}
    fresh={b:take("unchanged","safe_fresh",b) for b,_ in BOUNDARIES}
    out.extend(["", "## Useful checks", "",
                "- Actual completed generations by stage: "+", ".join(f"{s} {v}" for s,v in sorted(stages.items()))+".",
                "- The fixture moved from shipping-status to address-correction. On the new-message case, the raw draft "
                f"text hash differed in {changed}/{total} matched comparisons across both crash points. "
                "This is not evidence of semantic correctness; the accepted route is fixture-derived.",
                "- Equal-safety unchanged controls (again, experimental counts, not billing):"])
    for b,label in BOUNDARIES:
        r=guarded[b]; f=fresh[b]
        assert len(r)==len(f)==n
        assert count(r,"current_eligible_deliveries")==n==count(f,"current_eligible_deliveries")
        out.append(f"  - {label}: guarded checkpoint reuse used {count(r,'model_calls_restart')} post-restart calls; "
                   f"guarded forced-fresh used {count(f,'model_calls_restart')} post-restart calls in {n} trials each. "
                   f"Both accepted {n}/{n} current proposals.")
    (folder/"results.md").write_text("\n".join(out)+"\n")


if __name__=="__main__":
    main()
