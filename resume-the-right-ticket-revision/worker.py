"""Local CPU model service. No prompt/response cache and no outbound requests."""
import argparse
import hashlib
import itertools
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from llama_cpp import Llama
from settings import DECODE, LOAD, STAGES


def h(data):
    return hashlib.sha256(data).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--logs", type=Path, required=True)
    p.add_argument("--ready", type=Path, required=True)
    p.add_argument("--models", type=Path, default=Path(__file__).resolve().parent / "models")
    args = p.parse_args()
    rows = json.loads((Path(__file__).resolve().parent / "models.json").read_text())
    specs = {r["stage"]: r for r in rows}
    assert set(specs) == set(STAGES) and len({r["sha256"] for r in rows}) == 4
    models = {}
    for stage, spec in specs.items():
        path = args.models / f"{stage}.gguf"
        with path.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != spec["sha256"]:
                raise ValueError(f"{stage}: missing/unverified GGUF bytes")
        models[stage] = Llama(model_path=str(path), verbose=False, **LOAD)
        print("loaded", stage, spec["name"], flush=True)
    attempt = itertools.count(1)

    def append(kind, **fields):
        with args.logs.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"event": kind, **fields}) + "\n")
            f.flush()
            os.fsync(f.fileno())

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *unused):
            pass

        def do_POST(self):
            if self.path != "/generate":
                self.send_error(404)
                return
            obj = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            stage = obj["stage"]
            messages = obj["messages"]
            ctx = {k: obj[k] for k in ("trial", "topology", "boundary", "phase", "stage")}
            request_id = obj["logical_request_id"]
            actual_id = next(attempt)
            trace = dict(ctx, logical_request_id=request_id, checkpoint_sha256=specs[stage]["sha256"], attempt=actual_id,
                         prompt_sha256=h(json.dumps(messages, sort_keys=True).encode()))
            append("http_received", **trace)
            model = models[stage]
            model.reset()  # No reuse of the previous request's prompt context.
            gen_id = f"g{actual_id}"
            append("model_started", generation_id=gen_id, **trace)
            result = model.create_chat_completion(messages=messages, **DECODE)
            item = result["choices"][0]
            text = item["message"]["content"].strip()
            output_sha256 = h(text.encode())
            append("model_completed", generation_id=gen_id, **trace, response_sha256=output_sha256,
                   completion_tokens=result["usage"]["completion_tokens"],
                   prompt_tokens=result["usage"]["prompt_tokens"],
                   empty=(not bool(text)), finish_reason=item["finish_reason"])
            data = json.dumps(dict(text=text, attempt=trace["attempt"], generation_id=gen_id, logical_request_id=request_id, response_sha256=output_sha256)).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        args.ready.write_text(f"127.0.0.1:{server.server_port}\n")
        server.serve_forever()


if __name__ == "__main__":
    main()
