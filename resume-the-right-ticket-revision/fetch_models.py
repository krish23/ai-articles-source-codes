"""Download the four pinned public GGUFs; each file is verified by SHA-256."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen
import hashlib
import json
import shutil

ROOT = Path(__file__).resolve().parent


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fetch(spec):
    path = ROOT / "models" / (spec["stage"] + ".gguf")
    if path.is_file() and digest(path) == spec["sha256"]:
        print("verified existing", path.name, flush=True)
        return
    tmp = path.with_suffix(".part")
    url = f"https://huggingface.co/{spec['repo']}/resolve/{spec['revision']}/{quote(spec['file'])}?download=true"
    with urlopen(url, timeout=90) as response, tmp.open("wb") as stream:
        shutil.copyfileobj(response, stream)
    if digest(tmp) != spec["sha256"]:
        raise RuntimeError(f"Upstream file hash mismatch: {path.name}")
    tmp.replace(path)
    print("downloaded and verified", path.name, flush=True)


if __name__ == "__main__":
    (ROOT / "models").mkdir(exist_ok=True)
    items = json.loads((ROOT / "models.json").read_text())
    with ThreadPoolExecutor(max_workers=3) as executor:
        list(executor.map(fetch, items))
