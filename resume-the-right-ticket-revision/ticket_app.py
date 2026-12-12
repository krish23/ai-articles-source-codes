"""Run or restart a four-real-model LangGraph ticket workflow without external dispatch."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import TypedDict
from urllib.request import ProxyHandler, Request, build_opener

os.environ.update(LANGSMITH_TRACING="false", LANGCHAIN_TRACING="false", LANGCHAIN_TRACING_V2="false")
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph

from authority import SCENARIOS, accept, current_and_eligible, eligible, mutate, read
from settings import STAGES

HTTP = build_opener(ProxyHandler({}))
BOUNDARIES = ("draft_before_save", "review_after_save", "none")
POLICIES = ("blind", "guarded", "read_only", "safe_fresh")
INSTRUCTIONS = {
    "triage": "Classify this support ticket in a few words.",
    "specialist": "Suggest the next action in a few words. Use the newest customer instruction.",
    "draft": "Write a short customer reply about the latest request. Do not invent a resolution.",
    "review": "Review this reply against the newest customer message. Give a very short verdict.",
}


class State(TypedDict, total=False):
    ticket: dict
    triage: str
    specialist: str
    draft: str
    review: str


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def sha_obj(value):
    return sha(json.dumps(value, sort_keys=True, separators=(",", ":")))


def key(trial, t, suffix=""):
    return f"{trial}:{t['ticket_id']}:rev{t['semantic_rev']}{suffix}"


def cfg(thread_id):
    return {"configurable": {"thread_id": thread_id}}


def visible(t):
    # Exclude internal metadata, which cannot affect this reply by construction.
    return {k: t[k] for k in ("ticket_id", "semantic_rev", "status", "owner", "route", "customer_message")}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--phase", required=True, choices=("start", "resume", "mutate"))
    p.add_argument("--boundary", required=True, choices=BOUNDARIES)
    p.add_argument("--policy", required=True, choices=POLICIES)
    p.add_argument("--scenario", required=True, choices=SCENARIOS)
    p.add_argument("--seed", required=True, type=int)
    p.add_argument("--trial", required=True)
    p.add_argument("--graph-db", required=True)
    p.add_argument("--authority-db", required=True)
    p.add_argument("--events", required=True, type=Path)
    p.add_argument("--addr", required=True)
    args = p.parse_args()
    if args.phase == "mutate":
        assert args.scenario == "race"
        print(json.dumps(mutate(args.authority_db, "race", args.seed)))
        return
    host, _, port = args.addr.partition(":")
    if host != "127.0.0.1" or not port.isdigit() or not 1 <= int(port) <= 65535:
        p.error("Only a worker on 127.0.0.1 is permitted")
    ctx = {k: getattr(args, k) for k in ("trial", "boundary", "phase", "scenario", "policy")}
    target = {"draft_before_save": "draft", "review_after_save": "review", "none": None}[args.boundary]
    target_response = None
    dispatch_attempted = False

    def emit(event, **more):
        with args.events.open("a", encoding="utf-8") as f:
            f.write(json.dumps(dict(ctx, event=event, pid=os.getpid(), **more)) + "\n")
            f.flush()
            os.fsync(f.fileno())

    def inspect_committed(conf, wanted=None):
        with SqliteSaver.from_conn_string(args.graph_db) as independent:
            cp = independent.get_tuple(conf)
        assert cp is not None
        fields = cp.checkpoint["channel_values"]
        full = target in fields
        pending = any(row[1] == target for row in (cp.pending_writes or []))
        if wanted:
            assert full and sha(fields[target]) == wanted
            assert cp.checkpoint["id"] == conf["configurable"]["checkpoint_id"]
        else:
            assert not full and not pending
        assert not dispatch_attempted
        return dict(checkpoint_id=cp.checkpoint["id"], checkpoint_thread=conf["configurable"]["thread_id"],
                    target_in_full_checkpoint=full, target_in_pending_writes=pending,
                    target_checkpoint_hash=sha(fields[target]) if full else None,
                    dispatch_attempted_before_exit=dispatch_attempted)

    def kill():
        emit("abrupt_app_exit")
        os._exit(97)

    class BoundarySaver(SqliteSaver):
        def put(self, config, checkpoint, metadata, new_versions):
            saved = super().put(config, checkpoint, metadata, new_versions)
            if (args.phase == "start" and args.boundary == "review_after_save"
                    and "review" in checkpoint["channel_values"]):
                assert target_response is not None
                proof = inspect_committed(saved, target_response["response_sha256"])
                emit("after_final_commit", **proof, **target_response)
                kill()
            return saved

    def do_stage(stage, state, config):
        nonlocal target_response
        t = state["ticket"]
        run_id = config["configurable"]["thread_id"]
        prior = [f"{s}: {state[s]}" for s in STAGES[:STAGES.index(stage)]]
        content = [f"{t['ticket_id']} revision {t['semantic_rev']}, route {t['route']}. {t['customer_message']}", *prior]
        messages = [{"role": "system", "content": INSTRUCTIONS[stage]},
                    {"role": "user", "content": "\n".join(content)}]
        request_id = f"{run_id}:{stage}"
        data = json.dumps(dict(ctx, stage=stage, topology=args.policy, messages=messages,
                               logical_request_id=request_id)).encode()
        request = Request("http://"+args.addr+"/generate", data, {"Content-Type": "application/json"})
        with HTTP.open(request, timeout=220) as incoming:
            reply = json.load(incoming)
        out = reply.pop("text")
        assert sha(out) == reply["response_sha256"] and reply["logical_request_id"] == request_id
        emit("app_received_model_output", stage=stage, run_id=run_id, revision=t["semantic_rev"],
             route=t["route"], **reply)
        if stage == target:
            target_response = reply
            if args.phase == "start" and args.boundary == "draft_before_save":
                proof = inspect_committed(cfg(run_id))
                emit("before_draft_node_return", **proof, **reply)
                kill()
        return {stage: out}

    graph = StateGraph(State)
    for stage in STAGES:
        def node(state, config, stage=stage):
            return do_stage(stage, state, config)
        # LangGraph injects its RunnableConfig only when the argument has that annotation.
        from langchain_core.runnables import RunnableConfig
        node.__annotations__["config"] = RunnableConfig
        graph.add_node(stage, node)
    for a, b in zip((START, *STAGES), (*STAGES, END)):
        graph.add_edge(a, b)

    def make_proposal(result, run_id):
        assert all(s in result for s in STAGES)
        t = result["ticket"]
        products = {s: sha(result[s]) for s in STAGES}
        proposal = dict(ticket=t, payload_sha256=sha_obj({"from": visible(t), "products": products}))
        emit("proposal", run_id=run_id, ticket_revision=t["semantic_rev"], route=t["route"],
             product_hashes=products, payload_sha256=proposal["payload_sha256"])
        return proposal

    def finish(outcome, **more):
        emit("workflow_finished", outcome=outcome, **more)
        print(json.dumps({"outcome": outcome, **more}), flush=True)

    with BoundarySaver.from_conn_string(args.graph_db) as saver:
        saver.conn.execute("PRAGMA synchronous=FULL")
        app = graph.compile(checkpointer=saver)

        def fresh(t, suffix=""):
            thread_id = key(args.trial, t, suffix)
            emit("fresh_thread", run_id=thread_id, ticket_revision=t["semantic_rev"], route=t["route"])
            return make_proposal(app.invoke({"ticket": visible(t)}, cfg(thread_id), durability="sync"), thread_id)

        def resume(thread_id, snapshot):
            value = app.invoke(None, cfg(thread_id), durability="sync")
            if not snapshot.next and not (value and all(s in value for s in STAGES)):
                value = dict(snapshot.values)
            emit("resumed_thread", run_id=thread_id, was_terminal=not snapshot.next)
            return make_proposal(value, thread_id)

        if args.phase == "start":
            proposal = fresh(read(args.authority_db))
        else:
            current = read(args.authority_db)
            # Our test begins universally at r1; in production carry old thread+version in job metadata.
            original_id = f"{args.trial}:{current['ticket_id']}:rev1"
            snap = app.get_state(cfg(original_id))
            cp = saver.get_tuple(cfg(original_id))
            assert cp is not None and snap.values["ticket"]["semantic_rev"] == 1
            if args.boundary == "review_after_save":
                assert not snap.next and all(s in snap.values for s in STAGES)
            else:
                assert snap.next == ("draft",) and "draft" not in snap.values
            emit("checkpoint_on_restart", run_id=original_id, checkpoint_id=cp.checkpoint["id"],
                 next_nodes=list(snap.next), old_ticket_revision=snap.values["ticket"]["semantic_rev"],
                 old_route=snap.values["ticket"]["route"],
                 products={s: sha(snap.values[s]) for s in STAGES if s in snap.values})
            if args.policy == "blind":
                proposal = resume(original_id, snap)
            else:
                ok = current_and_eligible(snap.values["ticket"], current)
                emit("resume_preflight", current_revision=current["semantic_rev"], status=current["status"],
                     owner=current["owner"], current_metadata_revision=current["metadata_rev"], can_reuse=ok)
                if not eligible(current):
                    emit("abandoned_thread", run_id=original_id, reason="closed_or_reassigned")
                    finish("suppressed", revision=current["semantic_rev"], reason="closed_or_reassigned")
                    return
                if not ok:
                    emit("abandoned_thread", run_id=original_id, reason="different_semantic_revision")
                    proposal = fresh(current)
                elif args.policy == "safe_fresh":
                    emit("abandoned_thread", run_id=original_id, reason="force_fresh_control")
                    proposal = fresh(current, ":forced")
                else:
                    proposal = resume(original_id, snap)

        checked = args.policy in ("guarded", "safe_fresh")
        for attempt in (1, 2):
            if args.policy != "blind":
                just_read = read(args.authority_db)
                matched = current_and_eligible(proposal["ticket"], just_read)
                emit("final_read", proposal_revision=proposal["ticket"]["semantic_rev"],
                     observed_revision=just_read["semantic_rev"], status=just_read["status"],
                     owner=just_read["owner"], can_send=matched, attempt=attempt)
                if not matched:
                    if not eligible(just_read):
                        finish("suppressed", revision=just_read["semantic_rev"], reason="closed_or_reassigned")
                        return
                    if attempt == 1:
                        proposal = fresh(just_read)
                        continue
                    finish("held", revision=just_read["semantic_rev"], reason="stale_and_retry_budget_exhausted")
                    return
            if args.scenario == "race" and attempt == 1:
                # Separate process/connection commits between final read and the destination call.
                updated = subprocess.run([sys.executable, *[str(Path(__file__).resolve()), *sys.argv[1:]],
                                          "--phase", "mutate"], check=True, capture_output=True, text=True, timeout=20)
                event = json.loads(updated.stdout)
                emit("late_update_committed", revision=event["semantic_rev"], route=event["route"], attempt=attempt)
            dispatch_attempted = True
            dest = accept(args.authority_db, proposal, checked_atomically=checked)
            emit("destination", attempt=attempt, **dest)
            if dest["accepted"]:
                finish("accepted", revision=dest["proposal_rev"], route=dest["proposal_route"],
                       stale=bool(dest["stale_or_ineligible"]))
                return
            if attempt == 1:
                latest = read(args.authority_db)
                emit("retired_proposal", reason="destination_rejected", proposal_revision=dest["proposal_rev"],
                     current_revision=latest["semantic_rev"])
                if not eligible(latest):
                    finish("suppressed", revision=latest["semantic_rev"], reason="closed_or_reassigned")
                    return
                proposal = fresh(latest)
        finish("held", revision=read(args.authority_db)["semantic_rev"], reason="retry_budget_exhausted")


if __name__ == "__main__":
    main()
