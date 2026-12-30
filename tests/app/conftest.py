"""No test here asks a real language model."""

import os

for name in ("THEEK_LLM_KEY", "THEEK_LLM"):
    os.environ.pop(name, None)
