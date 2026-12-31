import os
import tempfile

# Isolate runtime data/config from the developer machine before importing fragclip.
os.environ.setdefault("FRAGCLIP_DATA", tempfile.mkdtemp(prefix="fragclip_test_data_"))
os.environ.setdefault("FRAGCLIP_CONFIG", tempfile.mkdtemp(prefix="fragclip_test_cfg_"))

import pytest  # noqa: E402

from fragclip.services import tools  # noqa: E402


@pytest.fixture(autouse=True)
def _no_real_game(monkeypatch):
    """Tests must never see (or touch) the CS2/Steam installed on the developer machine."""
    monkeypatch.setattr(tools, "find_cs2_folder", lambda: None)
    monkeypatch.setattr(tools, "cs2_running", lambda: False)
    monkeypatch.setattr(tools, "steam_running", lambda: False)
