"""Bridge the CLI's SessionStart command hook to the Python SDK callbacks."""

import json
import os
import sys
from pathlib import Path

event = json.load(sys.stdin)
Path(os.environ["SESSION_START_PATH"]).write_text(
    json.dumps({"session_id": event["session_id"], "source": event["source"]}), encoding="utf-8"
)
