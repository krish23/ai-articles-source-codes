"""Combine validated batches, independently cross-check CSV facts and bundle event traces."""
import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path

NUMERIC=("model_calls_initial","model_calls_restart","completed_generations","output_tokens","empty_model_outputs",
         "restart_old_revision_calls","restart_new_revision_calls","accepted_count","current_eligible_deliveries",
         "stale_or_ineligible_deliveries","false_suppressions","intended_suppressions","rejected_at_destination","attempts")
BASE={"unchanged","metadata","new_message","closed","reassigned","race"}


def rows(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",required=True,type=Path)
    p.add_argument("parts",nargs="+",type=Path)
    args=p.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    evidence=[]
    groups=defaultdict(list)
    worker=[]
    app=[]
    for part in args.parts:
        assert (part/"summary.json").is_file(), f"{part}: Needs a successfully completed trial batch"
        collected=rows(part/"verified.jsonl")
        names={r["trial"] for r in collected}
        worker_rows = [dict(worker_batch=part.name, **r) for r in rows(part/"worker.jsonl")]
        outcomes = defaultdict(list)
        for r in worker_rows:
            if r["event"]=="model_completed":
                outcomes[r["trial"]].append(r)
        assert names == set(outcomes) and len(worker_rows) == 3 * sum(len(v) for v in outcomes.values())
        worker.extend(worker_rows)
        for r in collected:
            trial=r["trial"]
            a=rows(part/(trial+".app.jsonl"))
            app.extend(a)
            accepts=[e for e in a if e["event"]=="destination" and e["accepted"]]
            assert len(accepts)==r["accepted_count"]
            assert sum(e["stale_or_ineligible"] for e in accepts)==r["stale_or_ineligible_deliveries"]
            assert sum(e["policy_pass"] for e in accepts)==r["current_eligible_deliveries"]
            assert len(outcomes[trial])==r["completed_generations"]
            assert len([e for e in a if e["event"]=="abrupt_app_exit"]) == r["app_process_crash"]
            groups[r["scenario"],r["policy"],r["boundary"]].append(r)
            evidence.append(r)
    seeds=sorted({r["seed"] for r in evidence if r["app_process_crash"]})
    expected={(s,p,b) for s in BASE for p in ("guarded","blind") for b in ("draft_before_save","review_after_save")}
    expected.update((s,p,b) for s,p in (("race","read_only"),("unchanged","safe_fresh"))
                    for b in ("draft_before_save","review_after_save"))
    control=("unchanged","guarded","none")
    assert set(groups) == expected | {control} and len(groups[control])==1
    assert len({r["trial"] for r in evidence})==len(evidence)==1+28*len(seeds)
    for group in expected:
        assert sorted(r["seed"] for r in groups[group]) == seeds
    result=dict(repeats_per_cell=len(seeds),seeds=seeds,no_crash_controls=1,total_workflows=len(evidence),
                crashed_app_processes=sum(r["app_process_crash"] for r in evidence),
                matched_initial_stage_fingerprints=sum(r["model_calls_initial"] for r in evidence if r["app_process_crash"]),
                totals={k:sum(r[k] for r in evidence) for k in NUMERIC}, cells=[])
    for (s,p,b), cohort in sorted(groups.items()):
        result["cells"].append(dict(scenario=s,policy=p,boundary=b,n=len(cohort),
                                    **{k:sum(r[k] for r in cohort) for k in NUMERIC}))
    with (args.out/"trials.csv").open("w",newline="") as f:
        writer=csv.DictWriter(f,[k for k in evidence[0] if k!="start_fingerprints"])
        writer.writeheader()
        writer.writerows({k:v for k,v in r.items() if k!="start_fingerprints"} for r in sorted(evidence,key=lambda r:r["trial"]))
    (args.out/"summary.json").write_text(json.dumps(result,indent=2)+"\n")
    for name,records in (("audit-app.jsonl",app),("audit-worker.jsonl",worker)):
        with (args.out/name).open("w") as f:
            for row in records:
                f.write(json.dumps(row)+"\n")
    print(json.dumps({k:v for k,v in result.items() if k!="cells"},indent=2))


if __name__=="__main__":
    main()
