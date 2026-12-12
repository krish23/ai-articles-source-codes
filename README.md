# AI Articles: source code

Runnable code, synthetic fixtures and measured traces for the articles in this repository.

## A saved AI reply can still be stale

A customer asks where a parcel is. After the AI application saves its work and crashes, the customer asks to correct the delivery address. The saved work is still recoverable, but it no longer answers the current request.

- [Main experiment and results](resume-the-right-ticket-revision/README.md): 281 workflows, including 280 deliberate process exits. Four distinct local CPU model files produced 1,424 completed generations. We compared blind resume, revision-aware resume with conditional destination acceptance, and an extra final-read-only race control.
- [Model sources and terms](THIRD_PARTY.md): exact revisions, checksums and download sizes.

The four model stages use real local inference. The tickets and the SQLite destination are synthetic. Nothing is sent to a customer. Each generation is capped at 12 tokens; the demo does not evaluate reply quality. This is a reproducible engineering example, not a claim about production incident rates, model quality, paid API usage, or exactly-once delivery.

![Workflow on restart and at acceptance](resume-the-right-ticket-revision/evidence/ticket-revision-workflow.svg)

## Quick start

Tested on **Debian GNU/Linux 13 (x86-64)** with **Python 3.12.16**, **SQLite 3.53.1**, **LangGraph 1.2.25**, **langgraph-checkpoint-sqlite 3.1.3** and **llama-cpp-python 0.3.38**. Use Bash and Python 3.12. Windows users can try a Linux environment such as WSL2; WSL2, native Windows and macOS were not verified. The four GGUF files require **1,536,233,440 bytes** of downloads in total (about **1.54 GB**), not including Python dependencies or generated evidence. No API key, GPU or paid inference service is needed. If no matching CPU wheel is available, the install can build from source and may require a C/C++ compiler and CMake.

From the repository root after cloning or extracting:

```bash
python3.12 -m venv .venv
. .venv/bin/activate
CMAKE_BUILD_PARALLEL_LEVEL=3 python -m pip install \
  --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu \
  -r resume-the-right-ticket-revision/requirements.lock.txt

# Tests of the acceptance rules; these run without any model downloads.
(cd resume-the-right-ticket-revision && python -m unittest -v test_authority)

# Download the four pinned files and verify their SHA-256 checksums.
python resume-the-right-ticket-revision/fetch_models.py

# Run the three late-update arms at the final saved checkpoint.
python resume-the-right-ticket-revision/run_matrix.py \
  --demo-race --repeats 1 --skip-control --output output-race-demo
```

The measured quick start used 4 generations each for blind send and final-read-only; each accepted the stale revision. The guarded arm rejected the stale proposal, rebuilt against the new revision, and accepted it after 8 total generations. These are simulated acceptances. Look in `output-race-demo/summary.json` and the per-arm app traces for the acceptance events.

The [main experiment README](resume-the-right-ticket-revision/README.md#reproduce) shows how to run all matched conditions and regenerate the chart.

Use a new output directory each time; the harness refuses to overwrite one. Do not run with Python's `-O` flag because the experiment checks its evidence with assertions.

## Licensing

The model downloads retain their upstream license terms and are not included in this repository. No explicit open-source license for this repository's own materials is included in this snapshot. A model's license does not apply to the article code or evidence.
