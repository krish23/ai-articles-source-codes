# Recovering a Customer Support Workflow with LangGraph Checkpoints

A customer asks **“Where is my parcel?”** The support workflow crashes. While the app is down, the customer adds **“Please fix my delivery address.”** When the app restarts, which saved model results can it still use?

This demo runs **four distinct local models on CPU** in a sequential LangGraph workflow. It compares resuming saved work with starting over and checks what happens when the customer changes the request during recovery.

The model calls are real. The tickets and helpdesk are simulated. Only the workflow app exits during each crash test. The inference worker stays running. The simulated helpdesk records its acceptance decision in SQLite. No messages are sent to customers.

This repository covers the checkpoint experiment. The separate follow-up using a LangGraph Store for customer preferences is outside this demo.

![Reference flow](evidence/ticket-revision-workflow.svg)

## The two checks solve different problems

1. **Before resuming**, the app compares the ticket ID, revision and owner saved in the checkpoint with the live ticket. If the ticket is open, assigned to automation and still matches, the app resumes the original thread. If the customer changed the request and automation can still reply, the app starts a fresh thread and runs all four models with the updated ticket. A closed or reassigned ticket stops the workflow. The original thread remains available for inspection.
2. **At acceptance**, the simulated helpdesk checks the proposal's ticket ID, revision and owner against the live ticket and confirms that it is still open and assigned to automation. It performs the check and records its decision in one SQLite `BEGIN IMMEDIATE` transaction. If a newer revision invalidates the proposal, the app can rebuild once while the ticket remains eligible. Further changes can leave the reply on hold.

The second check covers a gap the first one cannot close. In the late-update test, the app reads revision 1 and a separate process commits revision 2 immediately before the helpdesk receives the proposal. The experiment compares a final read alone with checking the ticket inside the acceptance transaction.

**The application decides which changes invalidate saved work.** The simulated helpdesk advances `semantic_rev` when the customer message, open status or owner changes. An internal color label advances a separate `metadata_rev` because it affects neither the model prompt nor permission to reply.

## Experimental design

| Node | Actual CPU model file |
| --- | --- |
| Triage | SmolLM2-135M-Instruct Q4_K_M |
| Specialist | SmolLM2-360M-Instruct Q4_K_M |
| Draft | Qwen2.5-0.5B-Instruct Q4_K_M |
| Review | TinyLlama-1.1B-Chat-v1.0 Q4_K_M |

These are four weights across three families, not four providers. Checkpoints and SHA-256 fingerprints are in `models.json`; weights are not bundled. The loopback worker resets model context for each request and has no result cache. HTTP receipt, actual model start, completion and response hash are logged separately. A logical request identifies revision, thread and node; each execution has its own generation ID within a worker.

- **Draft response before save:** The draft call returned text and the app verified its hash. The process exits before returning that output from the draft node. An independent connection confirms that neither a recoverable pending target write nor a full checkpoint contains the draft.
- **Final review already saved:** The app exits from an instrumented SQLite saver after stock commit and independent read-back of the exact final checkpoint and review result, but before the graph invocation returns or destination can be called. The recovered snapshot has no next node (`snapshot.next == ()`). The harness asserts the first process never attempted acceptance and that its destination SQLite log is still empty.
- **Resume:** Start a new application process. The same thread can use `app.invoke(None, config=config, durability="sync")`; a changed eligible ticket is a new keyed thread. Graph and authoritative ticket state use separate SQLite files, each with `synchronous=FULL`. The model worker stays alive.
- **Comparators:** Blind always restores the old thread and accepts unconditionally. Guarded uses both checks. The race-only final-read arm uses preflight and a successful last read, but no destination guard. The unchanged-only forced-fresh arm uses the same safe destination and recomputes the same revision on a distinct thread to isolate reuse from safety. One guarded no-exit arm verifies ordinary execution.
- **Fixtures:** Unchanged; internal metadata only; new customer message; closed; reassigned; and a customer change after the old proposal is ready and, where present, after the final read. Conditions use the same seed-specific ticket strings and four model configurations. Within each seed their shared initial-stage prompt and response hashes must match. Failures stop the test; a missing result is not counted as a zero.

## Measured results

The full experiment covered **281 workflows**, including 280 deliberate app exits and one no-crash control. The four models completed **1,424 generations**.

### What the simulated helpdesk accepted

Across six ticket scenarios and two crash points, the blind and guarded approaches each ran against ten matched tickets per condition.

| Recovery policy | Stale or ineligible proposals accepted | Current proposals accepted | Closed or reassigned tickets suppressed |
| --- | ---: | ---: | ---: |
| Blind resume | 80 of 120 | 40 of 120 | 0 of 120 |
| Revision-aware recovery with a check at acceptance | 0 of 120 | 80 of 120 | 40 of 120 |

In the guarded workflow, the app stopped before proposing a reply on all 40 closed or reassigned tickets.

### When the customer updated the ticket after the final read

In **20 additional trials** with a final read and no check at acceptance, the simulator accepted all 20 outdated proposals. In the 20 matched guarded trials, it rejected every outdated proposal and accepted all 20 replacements built from the updated ticket.

Those 20 guarded trials are included in the 120 guarded trials above.

### How much model work ran again on unchanged tickets

Both approaches used the same ticket and acceptance checks. Each cell below shows model generations **after restart**, per trial. Each approach ran ten trials at each crash point.

| Crash point | Resume the saved thread | Start the same graph over |
| --- | ---: | ---: |
| Draft returned before its result was saved | 2 | 4 |
| Final review already saved | 0 | 4 |

The simulator accepted a current proposal in all ten trials per approach at each crash point. The resume cases come from the guarded trials above. Starting over accounts for 20 additional trials.

Each generation was capped at **12 output tokens**. We measured which model calls ran, which ticket revision they used and which proposals the simulator accepted. We did not evaluate reply quality, latency or billing.

### Evidence

See [the measured summary](evidence/results.md), [individual trial CSV](evidence/trials.csv), [machine-readable summary](evidence/summary.json), and complete [app](evidence/audit-app.jsonl.gz) / [model worker](evidence/audit-worker.jsonl.gz) audit traces. To run the evidence reporting scripts on the archived traces, decompress both files alongside the archives with `gzip -dk evidence/audit-*.jsonl.gz` from the article directory. `worker_batch` disambiguates generation IDs across separately started workers.

![Stale acceptance counts and the final-read race](evidence/ticket-revision-results.svg)

A **current acceptance** means the proposal matched the live ticket's ID, revision, owner and eligibility when the simulator recorded its decision. An **intended suppression** means the app stopped because the ticket was closed or reassigned. A **false suppression** would leave an eligible ticket without an accepted proposal. Model-generation counts come from completed CPU inference calls.

## Reproduce

Tested on Linux x86-64 with Python 3.12, SQLite 3.53.1, LangGraph 1.2.25, SQLite checkpoint saver 3.1.3 and llama-cpp-python 0.3.38. Configuration: CPU only, 768-token context, two inference and batch threads, temperature 0, seed 42, up to 12 output tokens. The public models total about 1.54 GB. Internet is needed initially for libraries and weights only. Run without Python's `-O` optimization because the harness uses assertions for validation. Windows users can try these Linux commands in WSL; native Windows was not tested.

### Set up and run a pilot

Run these commands from the `resume-the-right-ticket-revision` directory. The pilot runs each of the 28 crash conditions once, plus one no-crash control, for **29 workflows**. It then generates the evidence files, figures and report.

```bash
python3.12 -m venv .venv
. .venv/bin/activate
CMAKE_BUILD_PARALLEL_LEVEL=3 python -m pip install \
  --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu \
  -r requirements.lock.txt
python fetch_models.py
python run_matrix.py --repeats 1 --output output-pilot
python merge_evidence.py --out output-pilot-evidence output-pilot
python render_figures.py output-pilot-evidence/trials.csv output-pilot-evidence
python report_measured.py output-pilot-evidence
```

### Other ways to run the demo

Use a new output directory for each run.

- **Acceptance-rule tests without model inference** — `python -m unittest -v test_authority`
- **Quick checkpoint walkthrough** — `python run_matrix.py --repeats 1 --skip-control --output output-recovery-demo` runs all 28 crash conditions once and skips the no-crash control. Open `output-recovery-demo/trials.csv` and the corresponding app logs to compare saved and live revisions.
- **Late-update walkthrough** — `python run_matrix.py --demo-race --repeats 1 --skip-control --output output-race-demo` runs three policies after the final review has been saved. Compare the blind, final-read-only and guarded results in the console and the `destination` events in each process trace.

The evidence merger expects all 28 conditions and one no-crash control across its input directories. Use the pilot or full experiment for report generation.

### Reproduce the full experiment

Run all 28 crash conditions with ten matched tickets each, plus one no-crash control, for **281 workflows**. The following commands also regenerate the measured report and figures.

```bash
python run_matrix.py --repeats 10 --output output-full
python merge_evidence.py --out output-full-evidence output-full
python render_figures.py output-full-evidence/trials.csv output-full-evidence
python report_measured.py output-full-evidence
```

To reproduce the faster batched execution in separate terminals, run seeds 1, 2–4, 5–7 and 8–10, using `--first-seed <start> --repeats <count>`; pass `--skip-control` to the last three commands. Give all four completed output folders to `merge_evidence.py`. Commands create new output folders and will not overwrite an existing trial run.

## What this does not prove

The route is deliberately assigned from fixture state to test the correct revision and ownership, not whether a model can classify a new request. The draft may differ but reply quality/factuality is not graded. This is a short synthetic run, not a production incident rate, multi-worker stress test, timed experiment, provider-billing measurement, disk/worker loss experiment, or exactly-once guarantee. We tested a forced application exit and two specific checkpoint boundaries. We did not test the gap between pending and full checkpoint writes, or delivery retries after a remote provider has accepted a message.

A local outbox can durably remember intent and make retries manageable, but an outbox read followed by an unconditional external send still has a race. Production needs a destination or shared authority that can actually condition the effect on the expected revision and actor, or a coordination protocol with equivalent guarantees. A local transaction cannot make a separate provider's send atomic. If the API cannot make the check part of the effect, document that guarantee gap and choose a product-appropriate fallback, such as draft-only/manual approval. Idempotency and exactly-once are separate issues.

## Related work

- [LangGraph persistence](https://docs.langchain.com/oss/python/langgraph/persistence) and [durable execution](https://docs.langchain.com/oss/python/langgraph/durable-execution) document the underlying checkpoint machinery.
- [SQLite isolation](https://sqlite.org/isolation.html) explains the transaction mechanism used for the local simulator.
- [Chatwoot PR #15133](https://github.com/chatwoot/chatwoot/pull/15133) discusses the analogous window between a final new-message check and reply storage. We did not test Chatwoot.
- [REVISE §4.1](https://arxiv.org/abs/2609.00643v1) is related work on versioned revisions and commit-time revalidation in LangGraph; its study excludes crash recovery. The contribution here is an empirical, runnable composition of restart, four real models, a changing ticket and the conditional destination, not a claim to have invented the pattern.
