"""Run from any working directory with an isolated interpreter."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from src.cli import main

raise SystemExit(main())
