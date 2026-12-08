"""Load the versioned schema shared by the builder and validator."""

import hashlib
import json

from ..collectors._common import ROOT

SCHEMA_PATH = ROOT / "knowledge_graph/schema/graph_schema.json"


def load_schema(path=SCHEMA_PATH):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def stable_id(prefix, *parts):
    key = json.dumps(parts, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return prefix + "-" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]
