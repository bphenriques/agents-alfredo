"""What Nix fills in: where the library, the plan and the programs meals talks to are."""

from pathlib import Path

PLAN = Path("@planFile@")
LIBRARY = Path("@library@")
SITE = "@site@"
COOKIDOO = "@cookidoo@"
MODEL_URL = "@modelUrl@"
RERANK_MODEL = "@rerankModel@"
