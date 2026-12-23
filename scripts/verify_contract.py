from __future__ import annotations

import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
SPEC_PATH = ROOT / "openapi" / "openapi.json"
DIGEST_PATH = ROOT / "openapi" / "contract.sha256"

expected = DIGEST_PATH.read_text(encoding="utf-8").strip().split()[0]
actual = hashlib.sha256(SPEC_PATH.read_bytes()).hexdigest()

if actual != expected:
    print(
        f"OpenAPI contract digest mismatch!\n  expected: {expected}\n  actual:   {actual}",
        file=sys.stderr,
    )
    sys.exit(1)

print(f"OpenAPI contract digest verified ({actual}).")
