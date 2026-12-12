"""Run matched fresh-process trials; verify real model/destination/checkpoint evidence."""
import argparse
import csv
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import subprocess
import sys
import time

from authority import SCENARIOS, dest_rows, eligible, initialize, mutate, read
from settings import STAGES

HERE = Path(__file__).resolve().parent


def rows(path):
    data = path.read_bytes()
    if data and not data.endswith(b"\n"):
        data = data.rsplit(b"\n", 1)[0] if b"\n" in data else b""
    return [json.loads(line) for line in data.splitlines()]


def check(name, seed, scenario, policy, boundary, app, minfer, dest, final, first_ticket, last_ticket, hashes):
    killed = boundary != "none"
    pre_save = boundary == "draft_before_save"
    active = scenario not in ("closed", "reassigned")
    changed = scenario in ("new_message", "closed", "reassigned", "race")
    atomic = policy in ("guarded", "safe_fresh")
    stale = changed and not atomic
    before_stages = list(STAGES[:-1] if pre_save else STAGES)
    old_remaining = list(STAGES[2:] if pre_save else ())
    sent = [row for row in dest if row["accepted"]]
    dst_events = [r for r in app if r["event"] == "destination"]
    assert dest == [dict(seq=i+1, **{k:r[k] for k in dest[i] if k != "seq"})
                    for i,r in enumerate(dst_events)] and len(dest) == len(dst_events)
    assert all(all(r[k] == d[k] for k in d if k != "seq") for r,d in zip(dst_events,dest))
    assert all(r["checked_atomically"] == int(atomic) for r in dest)
    assert len(sent) == int(active or not atomic)
    assert sum(r["stale_or_ineligible"] for r in dest) == int(stale)
    assert final["outcome"] == ("accepted" if sent else "suppressed")
    assert first_ticket["route"] == "shipping-status" and first_ticket["semantic_rev"] == 1
    assert last_ticket["semantic_rev"] == 1 + changed
    assert last_ticket["metadata_rev"] == 1 + (scenario == "metadata")
    assert eligible(last_ticket) == active
    if sent:
        assert sent[0]["proposal_rev"] == (1 if stale else last_ticket["semantic_rev"])
        assert final["revision"] == sent[0]["proposal_rev"]
        assert final["route"] == sent[0]["proposal_route"]
        assert final["stale"] == stale
        assert (sent[0]["proposal_route"] != sent[0]["current_route"]) == (stale and scenario in ("new_message", "race"))
    if scenario == "race":
        assert len(dst_events) == (2 if atomic else 1)
        update_at = next(i for i,r in enumerate(app) if r["event"] == "late_update_committed")
        first_at = next(i for i,r in enumerate(app) if r["event"] == "destination")
        assert first_at > update_at
        if policy != "blind":
            earlier = [i for i,r in enumerate(app) if r["event"] == "final_read" and r["attempt"] == 1]
            assert len(earlier) == 1 and earlier[0] < update_at
            assert app[earlier[0]]["can_send"] and app[earlier[0]]["observed_revision"] == 1
        assert app[update_at]["revision"] == dst_events[0]["current_rev"] == 2
        assert dst_events[0]["accepted"] == (not atomic) and not dst_events[0]["policy_pass"]
    else:
        assert not any(r["event"] == "late_update_committed" for r in app)
        assert len(dest) == int(active or not atomic)

    completed = [r for r in minfer if r["event"] == "model_completed"]
    generations = [r["generation_id"] for r in completed]
    assert len(minfer) == 3 * len(completed) and len(set(generations)) == len(generations)
    app_calls = [r for r in app if r["event"] == "app_received_model_output"]
    assert [x["generation_id"] for x in app_calls] == generations
    assert [x["response_sha256"] for x in app_calls] == [x["response_sha256"] for x in completed]
    for a,c in zip(app_calls, completed):
        assert c["checkpoint_sha256"] == hashes[c["stage"]]
        assert [r["event"] for r in minfer if r["attempt"] == c["attempt"]] == [
            "http_received", "model_started", "model_completed"]
        assert c["logical_request_id"] == a["logical_request_id"] == f'{a["run_id"]}:{a["stage"]}'
    starts = [r for r in app_calls if r["phase"] == "start"]
    retries = [r for r in app_calls if r["phase"] == "resume"]
    assert [r["stage"] for r in starts] == before_stages
    if not killed:
        want = []
    elif policy == "blind" or policy == "read_only":
        want = [(1,s) for s in old_remaining]
    elif policy == "safe_fresh":
        want = [(1,s) for s in STAGES]
        assert all(":forced" in r["run_id"] for r in retries)
    elif not active:
        want = []
    elif scenario == "new_message":
        want = [(2,s) for s in STAGES]
    elif scenario == "race":
        want = [(1,s) for s in old_remaining] + [(2,s) for s in STAGES]
    else:
        want = [(1,s) for s in old_remaining]
    assert [(r["revision"],r["stage"]) for r in retries] == want, (name, retries, want)
    initial_run = starts[0]["run_id"]
    new_calls = [r for r in retries if r["revision"] != 1]
    if new_calls:
        assert all(r["run_id"] != initial_run and r["route"] == "address-correction" for r in new_calls)
        old_triage = completed[0]
        new_triage = next(r for r in completed if r["logical_request_id"] == new_calls[0]["logical_request_id"])
        assert old_triage["prompt_sha256"] != new_triage["prompt_sha256"]
    pre_proof = final_proof = False
    if killed:
        assert not any(r["phase"] == "start" and r["event"] in ("destination","workflow_finished") for r in app)
        exit_ = [r for r in app if r["event"] == "abrupt_app_exit"]
        restart = [r for r in app if r["event"] == "checkpoint_on_restart"]
        assert len(exit_) == len(restart) == 1 and exit_[0]["pid"] != restart[0]["pid"]
        proof_name = "before_draft_node_return" if pre_save else "after_final_commit"
        proof = [r for r in app if r["event"] == proof_name]
        assert len(proof) == 1 and proof[0]["checkpoint_id"] == restart[0]["checkpoint_id"]
        assert not proof[0]["dispatch_attempted_before_exit"]
        if pre_save:
            assert not proof[0]["target_in_full_checkpoint"] and not proof[0]["target_in_pending_writes"]
            assert restart[0]["next_nodes"] == ["draft"]
            assert list(restart[0]["products"]) == list(STAGES[:2])
            pre_proof = True
        else:
            assert proof[0]["target_in_full_checkpoint"] and restart[0]["next_nodes"] == []
            assert proof[0]["target_checkpoint_hash"] == restart[0]["products"]["review"] == starts[-1]["response_sha256"]
            final_proof = True
    assert len([r for r in app if r["event"] == "workflow_finished"]) == 1

    start_fingerprints = [(r["stage"],r["prompt_sha256"],r["response_sha256"]) for r in completed if r["phase"]=="start"]
    return dict(trial=name, seed=seed, variant=seed % 10, scenario=scenario, policy=policy, boundary=boundary,
                app_process_crash=killed, model_calls_initial=len(starts), model_calls_restart=len(retries),
                completed_generations=len(completed), output_tokens=sum(r["completion_tokens"] for r in completed),
                empty_model_outputs=sum(r["empty"] for r in completed),
                restart_old_revision_calls=sum(r["revision"] == 1 for r in retries),
                restart_new_revision_calls=len(new_calls),
                accepted_count=len(sent), current_eligible_deliveries=sum(r["policy_pass"] for r in sent),
                stale_or_ineligible_deliveries=sum(r["stale_or_ineligible"] for r in sent),
                false_suppressions=int(active and not sent), intended_suppressions=int(not active and not sent),
                rejected_at_destination=sum(not r["accepted"] for r in dest), attempts=len(dest),
                authority_revision_final=last_ticket["semantic_rev"], authority_status_final=last_ticket["status"],
                authority_owner_final=last_ticket["owner"], authority_route_final=last_ticket["route"],
                accepted_revision=sent[0]["proposal_rev"] if sent else None,
                accepted_route=sent[0]["proposal_route"] if sent else None, pre_save_absence_proved=pre_proof,
                terminal_checkpoint_proved=final_proof, start_fingerprints=start_fingerprints)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repeats", type=int, default=10)
    p.add_argument("--parallel", type=int, default=3)
    p.add_argument("--first-seed", type=int, default=1)
    p.add_argument("--skip-control", action="store_true", help="For parallel batches; the complete experiment needs a control")
    p.add_argument("--demo-race", action="store_true", help="Only the three final-checkpoint race arms, not the complete matrix")
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--models", type=Path, default=HERE / "models")
    args = p.parse_args()
    assert 1 <= args.repeats <= 10 and 1 <= args.parallel <= 4 and 1 <= args.first_seed <= 10
    assert args.first_seed + args.repeats <= 11
    root = args.output.resolve()
    root.mkdir()
    hashes = {r["stage"]:r["sha256"] for r in json.loads((HERE/"models.json").read_text())}
    worklog, ready = root/"worker.jsonl", root/"ready.txt"
    verified = []
    with (root/"worker.log").open("w") as log, ThreadPoolExecutor(args.parallel) as workers:
        worker = subprocess.Popen([sys.executable, str(HERE/"worker.py"), "--models", str(args.models.resolve()),
                                   "--logs", str(worklog), "--ready", str(ready)], stdout=log, stderr=log)
        try:
            deadline = time.monotonic()+150
            while not ready.is_file() or not ready.stat().st_size:
                if worker.poll() is not None or time.monotonic()>deadline:
                    raise RuntimeError("Worker did not initialize; inspect worker.log")
                time.sleep(.06)
            addr = ready.read_text().strip()

            def trial(seed, scenario, policy, boundary):
                name = f"{seed:02}-{scenario}-{policy}-{boundary}"
                app_log = root/(name+".app.jsonl")
                authority_db = root/(name+".authority.sqlite")
                initial = initialize(authority_db, seed)
                cmd = [sys.executable, str(HERE/"ticket_app.py"), "--scenario", scenario, "--policy", policy,
                       "--boundary", boundary, "--trial", name, "--seed", str(seed),
                       "--authority-db", str(authority_db), "--graph-db", str(root/(name+".graph.sqlite")),
                       "--events", str(app_log), "--addr", addr, "--phase"]
                first = subprocess.run([*cmd,"start"], capture_output=True, text=True, timeout=450)
                if first.returncode != (0 if boundary == "none" else 97):
                    raise RuntimeError(f"{name} start failed ({first.returncode}):\n{first.stderr}")
                if boundary != "none":
                    assert not first.stdout.strip() and dest_rows(authority_db) == []
                    if scenario != "race":
                        mutate(authority_db, scenario, seed)
                    second = subprocess.run([*cmd,"resume"], capture_output=True, text=True, timeout=450)
                    if second.returncode != 0:
                        raise RuntimeError(f"{name} resumed failed ({second.returncode}):\n{second.stderr}")
                    final = json.loads(second.stdout)
                else:
                    final = json.loads(first.stdout)
                return check(name,seed,scenario,policy,boundary,rows(app_log),
                             [r for r in rows(worklog) if r["trial"]==name],dest_rows(authority_db),final,
                             initial,read(authority_db),hashes)

            def record(result):
                verified.append(result)
                with (root/"verified.jsonl").open("a",encoding="utf-8") as f:
                    f.write(json.dumps(result)+"\n")
                print(result["trial"], "gen", result["completed_generations"], "current/stale",
                      result["current_eligible_deliveries"], result["stale_or_ineligible_deliveries"],flush=True)

            if not args.skip_control:
                record(trial(0,"unchanged","guarded","none"))
            for n in range(args.first_seed,args.first_seed+args.repeats):
                conditions=[]
                for boundary in ("draft_before_save","review_after_save"):
                    conditions.extend((s,policy,boundary) for s in SCENARIOS for policy in ("blind","guarded"))
                    conditions.extend([("race","read_only",boundary),("unchanged","safe_fresh",boundary)])
                if args.demo_race:
                    conditions=[("race",p,"review_after_save") for p in ("blind","read_only","guarded")]
                if n % 2 == 0:
                    conditions.reverse()
                jobs=[workers.submit(trial,n,*condition) for condition in conditions]
                mistakes=[]
                batch=[]
                for job in as_completed(jobs):
                    try:
                        row = job.result()
                        record(row)
                        batch.append(row)
                    except Exception as e:
                        mistakes.append(repr(e))
                if mistakes:
                    (root/"failed-round.json").write_text(json.dumps(mistakes,indent=2)+"\n")
                    raise RuntimeError(f"Round {n} failed: {mistakes}")
                reference = [r for r in batch if r["boundary"]=="review_after_save"][0]["start_fingerprints"]
                for r in batch:
                    assert r["start_fingerprints"] == reference[:r["model_calls_initial"]], r["trial"]
                print(f"VERIFIED_MATCHED_ROUND {n} of {args.first_seed+args.repeats-1}",flush=True)
        finally:
            worker.terminate()
            try:
                worker.wait(timeout=10)
            except subprocess.TimeoutExpired:
                worker.kill()
                worker.wait()

    numeric = ("model_calls_initial","model_calls_restart","completed_generations","output_tokens","empty_model_outputs",
               "restart_old_revision_calls","restart_new_revision_calls","accepted_count","current_eligible_deliveries",
               "stale_or_ineligible_deliveries","false_suppressions","intended_suppressions","rejected_at_destination","attempts")
    groups=sorted({(r["scenario"],r["policy"],r["boundary"]) for r in verified})
    cells=[]
    for s,p,b in groups:
        cohort = [r for r in verified if (r["scenario"],r["policy"],r["boundary"])==(s,p,b)]
        assert len(cohort) == (1 if b=="none" else args.repeats)
        cells.append(dict(scenario=s,policy=p,boundary=b,n=len(cohort),
                          **{k:sum(r[k] for r in cohort) for k in numeric}))
    result=dict(repeats_per_cell=args.repeats,no_crash_controls=int(not args.skip_control),total_workflows=len(verified),
                crashed_app_processes=sum(r["app_process_crash"] for r in verified),
                matched_initial_stage_fingerprints=sum(r["model_calls_initial"] for r in verified if r["app_process_crash"]),
                totals={k:sum(r[k] for r in verified) for k in numeric}, cells=cells)
    with (root/"trials.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, [key for key in verified[0] if key!="start_fingerprints"])
        w.writeheader()
        w.writerows({k:v for k,v in r.items() if k!="start_fingerprints"} for r in sorted(verified, key=lambda r:r["trial"]))
    (root/"summary.json").write_text(json.dumps(result,indent=2)+"\n")
    print("PASS",json.dumps({k:v for k,v in result.items() if k!="cells"}),flush=True)


if __name__ == "__main__":
    main()
