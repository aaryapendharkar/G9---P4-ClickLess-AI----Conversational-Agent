"""load_items reads benchmark JSONL as UTF-8 on every platform (Windows defaults to cp1252)."""

import json

from clickless.config import repo_path
from evaluation.schema import load_items


def test_load_items_reads_non_ascii_text_as_utf8(tmp_path):
    line = repo_path("benchmark/requests/test/test.jsonl").read_text(encoding="utf-8").splitlines()[0]
    item = json.loads(line)
    item["text"] = "From Tempe to Flagstaff, I’d like a café stop — 60% battery."
    path = tmp_path / "items.jsonl"
    path.write_text(json.dumps(item, ensure_ascii=False) + "\n", encoding="utf-8")
    (loaded,) = load_items(path)
    assert loaded.text == item["text"]
