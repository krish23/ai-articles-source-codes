STAGES = ("triage", "specialist", "draft", "review")
LOAD = {"n_ctx": 768, "n_threads": 2, "n_threads_batch": 2, "n_gpu_layers": 0}
DECODE = {"temperature": 0, "seed": 42, "max_tokens": 12}
CRASH_POINTS = ("before_draft", "after_draft_return")
