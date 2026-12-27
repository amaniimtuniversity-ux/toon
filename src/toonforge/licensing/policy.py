"""Conservative license policy; no unverified model-license claims."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from toonforge.core.models import Asset, LicenseRecord


@dataclass(frozen=True)
class PolicyDecision:
    "Public contract for PolicyDecision."

    decision: str
    reasons: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        "Perform the as dict operation."
        return {"decision": self.decision, "reasons": self.reasons}


CATALOG: dict[str, LicenseRecord] = {
    "public domain": LicenseRecord(
        identifier="Public Domain",
        name="Public Domain",
        commercial_ok=True,
        verification="verified",
    ),
    "cc0": LicenseRecord(
        identifier="CC0", name="CC0 1.0", commercial_ok=True, verification="verified"
    ),
    "cc0-1.0": LicenseRecord(
        identifier="CC0", name="CC0 1.0", commercial_ok=True, verification="verified"
    ),
    "cc by": LicenseRecord(
        identifier="CC BY",
        name="Creative Commons Attribution",
        commercial_ok=True,
        attribution_required=True,
        verification="verified",
    ),
    "cc-by": LicenseRecord(
        identifier="CC BY",
        name="Creative Commons Attribution",
        commercial_ok=True,
        attribution_required=True,
        verification="verified",
    ),
    "cc by-4.0": LicenseRecord(
        identifier="CC BY",
        name="Creative Commons Attribution 4.0",
        commercial_ok=True,
        attribution_required=True,
        verification="verified",
    ),
    "cc by-sa": LicenseRecord(
        identifier="CC BY-SA",
        name="Creative Commons Attribution-ShareAlike",
        commercial_ok=True,
        attribution_required=True,
        share_alike=True,
        verification="verified",
    ),
    "cc-by-sa-4.0": LicenseRecord(
        identifier="CC BY-SA",
        name="Creative Commons Attribution-ShareAlike 4.0",
        commercial_ok=True,
        attribution_required=True,
        share_alike=True,
        verification="verified",
    ),
    "cc by-nc": LicenseRecord(
        identifier="CC BY-NC",
        name="Creative Commons Attribution-NonCommercial",
        commercial_ok=False,
        attribution_required=True,
        verification="verified",
    ),
    "cc-by-nc-4.0": LicenseRecord(
        identifier="CC BY-NC",
        name="Creative Commons Attribution-NonCommercial 4.0",
        commercial_ok=False,
        attribution_required=True,
        verification="verified",
    ),
    "apache-2.0": LicenseRecord(
        identifier="Apache-2.0",
        name="Apache License 2.0",
        commercial_ok=True,
        attribution_required=True,
        verification="verified",
    ),
    "mit": LicenseRecord(
        identifier="MIT",
        name="MIT License",
        commercial_ok=True,
        attribution_required=True,
        verification="verified",
    ),
    "openrail": LicenseRecord(
        identifier="OpenRAIL",
        name="OpenRAIL variant",
        commercial_ok=True,
        attribution_required=True,
        verification="verify",
    ),
    "openrail-m": LicenseRecord(
        identifier="OpenRAIL",
        name="OpenRAIL-M variant",
        commercial_ok=True,
        attribution_required=True,
        verification="verify",
    ),
    "openrail-com+": LicenseRecord(
        identifier="OpenRAIL-Com+",
        name="OpenRAIL-Com+ variant",
        commercial_ok=True,
        attribution_required=True,
        verification="verify",
    ),
    "cc-by-nd": LicenseRecord(
        identifier="CC BY-ND",
        name="Creative Commons Attribution-NoDerivatives",
        commercial_ok=True,
        attribution_required=True,
        verification="verify",
    ),
    "cc-by-nc-nd": LicenseRecord(
        identifier="CC BY-NC-ND",
        name="Creative Commons Attribution-NonCommercial-NoDerivatives",
        commercial_ok=False,
        attribution_required=True,
        verification="verify",
    ),
    "custom/non-commercial": LicenseRecord(
        identifier="custom/non-commercial",
        name="Custom non-commercial",
        commercial_ok=False,
        verification="verify",
    ),
    "unknown": LicenseRecord(
        identifier="unknown", name="Unknown", commercial_ok=False, verification="verify"
    ),
}


def normalize_license(value: str | LicenseRecord) -> LicenseRecord:
    "Perform the normalize license operation."
    if isinstance(value, LicenseRecord):
        return value
    key = value.strip().casefold().replace("_", "-")
    if key in CATALOG:
        return CATALOG[key].model_copy(deep=True)
    # Accept common SPDX-like suffixes without guessing at custom terms.
    for prefix, record in CATALOG.items():
        if key.startswith(prefix + "-") or key.startswith(prefix + " "):
            return record.model_copy(deep=True)
    return LicenseRecord(
        identifier="unknown", name=value or "Unknown", commercial_ok=False, verification="verify"
    )


class PolicyEngine:
    """Return allow/warn/block with reasons for personal or commercial use."""

    def __init__(self, mode: str = "personal") -> None:
        if mode not in {"personal", "commercial-safe", "permissive-research"}:
            raise ValueError("Unknown licensing policy mode")
        self.mode = mode

    def evaluate(
        self, value: str | LicenseRecord, *, commercial: bool | None = None
    ) -> PolicyDecision:
        "Perform the evaluate operation."
        record = normalize_license(value)
        is_commercial = self.mode == "commercial-safe" if commercial is None else commercial
        reasons: list[str] = []
        decision = "allow"
        identifier = record.identifier.casefold()
        if record.verification == "verify":
            reasons.append("license or model terms require verification")
            if decision == "allow":
                decision = "warn"
        if identifier in {"unknown", "custom/non-commercial"} or not record.commercial_ok:
            if is_commercial:
                decision = "block"
                reasons.append("commercial use is blocked for unknown or non-commercial terms")
            elif self.mode == "personal":
                decision = "warn" if decision == "allow" else decision
                reasons.append("non-commercial or unknown license; personal use only")
            else:
                decision = "warn"
                reasons.append("non-commercial or unknown license; research/personal use only")
        if record.attribution_required:
            reasons.append("attribution may be required")
            if decision == "allow":
                decision = "warn"
        if record.share_alike and is_commercial:
            reasons.append("share-alike terms apply to commercial outputs")
            if decision == "allow":
                decision = "warn"
        if self.mode == "commercial-safe":
            if is_commercial and record.identifier.casefold() == "unknown":
                decision = "block"
            elif is_commercial and record.verification != "verified":
                decision = "block"
                reasons.append("commercial use requires verified terms")
            elif is_commercial and record.share_alike:
                decision = "block"
                reasons.append("share-alike terms block commercial-safe output")
            elif decision == "allow" and not record.commercial_ok:
                decision = "block"
                reasons.append("commercial use requires non-commercial permission")
            elif decision == "allow" and record.attribution_required:
                # Attribution obligations still require explicit handling.
                decision = "warn"
                reasons.append("commercial-safe output requires attribution review")
        return PolicyDecision(decision, reasons)

    def evaluate_asset(self, asset: Asset, *, commercial: bool | None = None) -> PolicyDecision:
        "Perform the evaluate asset operation."
        return self.evaluate(asset.license or asset.provenance.license, commercial=commercial)
