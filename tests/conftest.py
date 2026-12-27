import os
import tempfile

# Isolate runtime data/config from the developer machine before importing fragclip.
os.environ.setdefault("FRAGCLIP_DATA", tempfile.mkdtemp(prefix="fragclip_test_data_"))
os.environ.setdefault("FRAGCLIP_CONFIG", tempfile.mkdtemp(prefix="fragclip_test_cfg_"))
