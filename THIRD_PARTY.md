# Third-party models and dependencies

The experiment runs four publicly available Q4_K_M quantizations locally on CPU. The named maintainers host the downloads. This repository contains downloader code and SHA-256 checksums, not copies of any model weights or Python packages.

| Role | Pinned upstream repository | Bytes | Upstream license label |
|---|---|---:|---|
| Triage | [bartowski/SmolLM2-135M-Instruct-GGUF (09816ac)](https://huggingface.co/bartowski/SmolLM2-135M-Instruct-GGUF/tree/09816acd5d99df7be770d85ea30822623dab342c) | 105,454,432 | Apache-2.0 |
| Specialist | [bartowski/SmolLM2-360M-Instruct-GGUF (7be6f65)](https://huggingface.co/bartowski/SmolLM2-360M-Instruct-GGUF/tree/7be6f65f1db715fe5dc5a4634c0d459b4eed42ec) | 270,590,880 | Apache-2.0 |
| Draft | [Qwen/Qwen2.5-0.5B-Instruct-GGUF (9217f5d)](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/tree/9217f5db79a29953eb74d5343926648285ec7e67) | 491,400,032 | Apache-2.0 |
| Review | [TheBloke/TinyLlama-1.1B-Chat-v1.0-GGUF (52e7645)](https://huggingface.co/TheBloke/TinyLlama-1.1B-Chat-v1.0-GGUF/tree/52e7645ba7c309695bec7ac98f4f005b139cf465) | 668,788,096 | Apache-2.0 |

The full filenames, immutable commit revisions and SHA-256 checksums are in [models.json](resume-the-right-ticket-revision/models.json). The upstream license labels above describe these model revisions only. Follow upstream terms if redistributing model weights or packages. Python dependencies are installed separately from the version-pinned [lock file](resume-the-right-ticket-revision/requirements.lock.txt), and retain their own licenses.
