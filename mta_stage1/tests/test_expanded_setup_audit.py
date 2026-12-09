"""Fast static audit tests for expanded setup routing and turnaround safety."""
from pathlib import Path
import sys
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from audit_expanded_setup import audit_setup

SETUP_V5 = Path(__file__).resolve().parents[2] / "runs/expanded_setup_v5_20261208"


@pytest.mark.skipif(not SETUP_V5.exists(), reason="v5 setup directory not built locally")
def test_v5_setup_static_audit_clean():
    res = audit_setup(SETUP_V5)
    assert res["storage_issues"] == []
    assert res["turnaround_slot_hits"] == []
    # No empty movement may travel >500m wrong-way outside terminal areas on any
    # one-way mainline track or blocked reversible express track (IRT-P-M allows
    # the 701m Westchester Yard throat connection).
    allowed_reversible = {"IRT-J-M::part0", "IRT-W-M::part0", "IRT-F-M::part0", "IND-B-3/4::part0"}
    bad_counterflow = [
        r for r in res["counterflow_outside_revenue"]
        if r["part_id"] not in allowed_reversible
        and r["max_uncov_nonterm_m"] > (750.0 if r["part_id"] == "IRT-P-M::part0" else 500.0)
    ]
    assert bad_counterflow == [], f"Wrong-way empty routing: {bad_counterflow}"
    # G08N -> G08S repositions in empty_paths must use the 1-reversal lower-level relay
    # (never crossing IND-D-3/IND-D-4).
    import json
    for fn, mid in [
        ("B_10-717d8f0580d57fe3.json", "B_10:717d8f0580d57fe3:departure:ec2205cfb7e65b5b"),
        ("B_8-e31495f2fa55ae3f.json", "B_8:e31495f2fa55ae3f:departure:82dadcd502614bf6"),
    ]:
        rows = json.loads((SETUP_V5 / "empty_paths" / fn).read_text())
        m = next(r for r in rows if r["id"] == mid)
        assert m["reversals"] == 1, f"{mid} has {m['reversals']} reversals"
        parts = {s["part_id"] for ph in m["phases"] for s in ph["segments"]}
        assert not (parts & {"IND-D-3::part0", "IND-D-4::part0"}), f"{mid} crosses QBL express: {parts}"
