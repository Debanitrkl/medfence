import json
import os
from pathlib import Path

import pytest
from hypothesis import HealthCheck, settings

from medfence import load_rulepack

GOLDEN = Path(__file__).resolve().parent.parent / "golden" / "golden_set.json"

# "ci" is reproducible (derandomized) and deeper; local default is fast + random.
settings.register_profile(
    "ci",
    max_examples=200,
    derandomize=True,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
settings.register_profile("dev", max_examples=50, deadline=None)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "dev"))


@pytest.fixture(scope="session")
def rp():
    return load_rulepack()


@pytest.fixture(scope="session")
def golden_docs():
    return json.loads(GOLDEN.read_text(encoding="utf-8"))
