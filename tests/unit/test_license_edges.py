from __future__ import annotations

from toonforge.core.models import LicenseRecord
from toonforge.licensing.policy import CATALOG, PolicyEngine, normalize_license


def test_all_license_categories_and_decision_branches() -> None:
    for key, record in CATALOG.items():
        assert normalize_license(key).identifier == record.identifier
        for mode in ("personal", "commercial-safe", "permissive-research"):
            for commercial in (False, True):
                assert PolicyEngine(mode).evaluate(record, commercial=commercial).decision in {
                    "allow",
                    "warn",
                    "block",
                }
    custom = LicenseRecord(
        identifier="custom", name="Custom", commercial_ok=True, verification="verified"
    )
    assert PolicyEngine("personal").evaluate(custom, commercial=False).decision == "allow"
    assert normalize_license("some-unknown-license").verification == "verify"
    assert PolicyEngine("commercial-safe").evaluate("CC BY-SA", commercial=True).decision == "block"
    assert PolicyEngine("commercial-safe").evaluate("CC0", commercial=True).decision == "allow"
    assert PolicyEngine("commercial-safe").evaluate("unknown", commercial=True).decision == "block"
    assert (
        PolicyEngine("commercial-safe").evaluate("OpenRAIL-Com+", commercial=True).decision
        == "block"
    )
    assert (
        PolicyEngine("permissive-research").evaluate("CC BY-NC", commercial=False).decision
        == "warn"
    )
    assert PolicyEngine("commercial-safe").evaluate("OpenRAIL", commercial=False).decision == "warn"
