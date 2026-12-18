"""The koine these tests read: a koine-grammar checkout, named by KOINE_GRAMMAR_ROOT or
standing beside koine-check. The checker under test is this package's, wherever it runs from.
"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
SRC = HERE.parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

ROOT = Path(os.environ.get("KOINE_GRAMMAR_ROOT") or HERE.parents[2] / "koine-grammar").expanduser().resolve()
if not (ROOT / "koine.yaml").is_file():
    raise SystemExit(f"These tests read a koine-grammar checkout and found none at {ROOT}. Clone "
                     f"https://github.com/OpenKoine/koine-grammar beside koine-check, or set KOINE_GRAMMAR_ROOT.")
