"""The HTTP contract (paths, parameters, bodies, status codes) must only change on purpose.

The OpenAPI document of the app is compared with tests/snapshots/openapi.json. After an intended
API change, regenerate the snapshot with:

    ORYLUNEX_UPDATE_SNAPSHOT=1 uv run pytest tests/test_api_contract.py
"""

import json
import os
from pathlib import Path

from signing import make_app

SNAPSHOT = Path(__file__).parent / "snapshots" / "openapi.json"


def current_contract(tmp_path, static_dir) -> dict:
    app = make_app(tmp_path / "contract.db", static_dir=static_dir, files_dir=tmp_path / "files")
    # Round-trip through JSON so the comparison sees exactly what is stored in the snapshot.
    return json.loads(json.dumps(app.openapi()))


def test_openapi_matches_snapshot(tmp_path, static_dir):
    contract = current_contract(tmp_path, static_dir)
    if os.environ.get("ORYLUNEX_UPDATE_SNAPSHOT") == "1":
        SNAPSHOT.write_text(json.dumps(contract, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    expected = json.loads(SNAPSHOT.read_text())
    assert contract == expected, (
        "The API contract changed. If the change is intended, regenerate the snapshot "
        "(see the docstring of this module)."
    )
