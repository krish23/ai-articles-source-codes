# A saved AI reply can still be stale

A support app restarts with a saved draft for **“Where is my parcel?”** But the customer has since asked **“Please fix my delivery address.”** The checkpoint can still be recovered correctly. The question is whether the app should use it.

We ran a sequential LangGraph support workflow with **four distinct real local model files**. We ended only the application process at known checkpoint boundaries, changed the fixture ticket where specified, then restarted the app. A SQLite record stands in for actual destination acceptance. **No customer, network messaging API, paid inference, or live ticketing system was used.**

![Reference flow](evidence/ticket-revision-workflow.svg)

## The two checks solve different problems

1. **Before resuming:** Compare the old thread's ticket revision with the authoritative ticket. Resume a matching open, owned ticket. For a relevant customer change, abandon the old thread and run a thread keyed to the new semantic revision. If the ticket is closed or no longer owned by the automation, do not auto-send. The old history remains available for audit; we do not modify or implicitly invalidate it.
2. **At acceptance:** Pass the expected ticket ID, semantic revision and owner to the destination. The fixture rechecks them, along with open status and automation ownership, in a SQLite `BEGIN IMMEDIATE` transaction that also records the acceptance or rejection. This is a **compare and accept** operation. A stale rejection triggers another authoritative read and, if still eligible, a single attempt to rebuild and submit against the new revision. The bounded retry is not a liveness guarantee.

A caller-side final read alone leaves a gap before transmission. To isolate it, one arm passes the final read at revision 1, then a separate process commits the new message before the simulated destination is called. The blind destination still accepts the obsolete proposal; the guarded destination checks under the transaction instead. The same update is inserted before acceptance in the no-final-read baseline. The conditional destination protects the effect; the earlier guard prevents needless work and unnecessary attempts.

**Semantics are an application policy, not a framework feature.** The fixture increments `semantic_rev` when the customer message, open status, or owner changes. An internal UI color label increments a separate `metadata_rev` and never enters the model's prompt or authorization rule. Do not use a metadata exception for a field that can change a reply or permission.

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

See [the measured summary](evidence/results.md), [individual trial CSV](evidence/trials.csv), [machine-readable summary](evidence/summary.json), and complete [app](evidence/audit-app.jsonl.gz) / [model worker](evidence/audit-worker.jsonl.gz) audit traces. To run the evidence reporting scripts on the archived traces, decompress both files alongside the archives with `gzip -dk evidence/audit-*.jsonl.gz` from the article directory. `worker_batch` disambiguates generation IDs across separately started workers.

![Stale acceptance counts and the final-read race](evidence/ticket-revision-results.svg)

We report a **current eligible acceptance** only when the accepted ticket snapshot matches revision/owner and policy at acceptance time. A blind acceptance after closing or reassignment counts as stale/ineligible, not as a successful current reply. **Intended suppression** means a closed or reassigned ticket received nothing; **false suppression** is a still-eligible ticket with no accepted proposal. Stale acceptances are separate from suppressions. Model-call counts are actual CPU executions. They are not HTTP retries alone, API costs, nor a latency comparison.

## Reproduce

Tested on Linux x86-64 with Python 3.12, SQLite 3.53.1, LangGraph 1.2.25, SQLite checkpoint saver 3.1.3 and llama-cpp-python 0.3.38. Configuration: CPU only, 768-token context, two inference and batch threads, temperature 0, seed 42, up to 12 output tokens. The public models total about 1.54 GB. Internet is needed initially for libraries and weights only. Run without Python's `-O` optimization because the harness uses assertions for validation. Windows users can try these Linux commands in WSL; native Windows was not tested.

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

For a smaller three-arm walkthrough, run `python run_matrix.py --demo-race --repeats 1 --skip-control --output output-race-demo`. Start with the three result lines in the console, then read each process trace and its `destination` events. Its subset does not go into the full-matrix merger. Simulator-only tests: `python -m unittest -v test_authority`.

For all ten paired seeds, run `python run_matrix.py --repeats 10 --output output-full`, then provide `output-full` to `merge_evidence.py`. To reproduce the faster batched execution in separate terminals, run seeds 1, 2–4, 5–7 and 8–10, using `--first-seed <start> --repeats <count>`; pass `--skip-control` to the last three commands. Give all four completed output folders to `merge_evidence.py`. Commands create new output folders and will not overwrite an existing trial run.

## What this does not prove

The route is deliberately assigned from fixture state to test the correct revision and ownership, not whether a model can classify a new request. The draft may differ but reply quality/factuality is not graded. This is a short synthetic run, not a production incident rate, multi-worker stress test, timed experiment, provider-billing measurement, disk/worker loss experiment, or exactly-once guarantee. We tested a forced application exit and two specific checkpoint boundaries. We did not test the gap between pending and full checkpoint writes, or delivery retries after a remote provider has accepted a message.

A local outbox can durably remember intent and make retries manageable, but an outbox read followed by an unconditional external send still has a race. Production needs a destination or shared authority that can actually condition the effect on the expected revision and actor, or a coordination protocol with equivalent guarantees. A local transaction cannot make a separate provider's send atomic. If the API cannot make the check part of the effect, document that guarantee gap and choose a product-appropriate fallback, such as draft-only/manual approval. Idempotency and exactly-once are separate issues.

## Related work

- [LangGraph persistence](https://docs.langchain.com/oss/python/langgraph/persistence) and [durable execution](https://docs.langchain.com/oss/python/langgraph/durable-execution) document the underlying checkpoint machinery.
- [SQLite isolation](https://sqlite.org/isolation.html) explains the transaction mechanism used for the local simulator.
- [Chatwoot PR #15133](https://github.com/chatwoot/chatwoot/pull/15133) discusses the analogous window between a final new-message check and reply storage. We did not test Chatwoot.
- [REVISE §4.1](https://arxiv.org/abs/2609.00643v1) is related work on versioned revisions and commit-time revalidation in LangGraph; its study excludes crash recovery. The contribution here is an empirical, runnable composition of restart, four real models, a changing ticket and the conditional destination, not a claim to have invented the pattern.
