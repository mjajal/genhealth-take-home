"""Run the real extractor on one PDF and print the result (fields only, for the developer). Needs ANTHROPIC_API_KEY."""

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.extractor import ClaudeExtractor

pdf = Path(sys.argv[1]).read_bytes()
t = time.monotonic()
result = ClaudeExtractor().extract(pdf)
print(json.dumps(result.model_dump(mode="json"), indent=2))
print(f"seconds: {time.monotonic() - t:.1f}")
