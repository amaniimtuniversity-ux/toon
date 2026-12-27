"""Human and JSON doctor checks with actionable remediation."""

from __future__ import annotations

from dataclasses import dataclass

from toonforge.core.ffmpeg import find_ffmpeg
from toonforge.env.hardware import HardwareInfo


@dataclass(frozen=True)
class DoctorCheck:
    "Public contract for DoctorCheck."

    name: str
    status: str
    detail: str
    fix: str = ""

    def as_dict(self) -> dict[str, str]:
        "Perform the as dict operation."
        return {"name": self.name, "status": self.status, "detail": self.detail, "fix": self.fix}


def run_doctor(hardware: HardwareInfo) -> list[DoctorCheck]:
    "Perform the run doctor operation."
    checks: list[DoctorCheck] = []
    checks.append(
        DoctorCheck(
            "Python environment",
            "PASS",
            f"{hardware.platform}; {hardware.cpu_count} CPUs; {hardware.ram_gb:.1f} GB RAM",
        )
    )
    if hardware.ram_gb < 4:
        checks.append(
            DoctorCheck(
                "Memory",
                "WARN",
                f"Only {hardware.ram_gb:.1f} GB RAM",
                "Use LITE profile and local draft providers",
            )
        )
    else:
        checks.append(DoctorCheck("Memory", "PASS", f"{hardware.ram_gb:.1f} GB available"))
    if hardware.gpus:
        checks.append(
            DoctorCheck(
                "GPU", "PASS", "; ".join(f"{g.name} ({g.vram_gb:.1f} GB)" for g in hardware.gpus)
            )
        )
    else:
        checks.append(
            DoctorCheck(
                "GPU",
                "WARN",
                "No GPU detected; CPU/mock providers remain usable",
                "Install a compatible NVIDIA driver for local GPU providers",
            )
        )
    if hardware.disk_gb < 5:
        checks.append(
            DoctorCheck(
                "Disk",
                "WARN",
                f"Only {hardware.disk_gb:.1f} GB free",
                "Free disk space or relocate TOONFORGE_WORKSPACE",
            )
        )
    else:
        checks.append(DoctorCheck("Disk", "PASS", f"{hardware.disk_gb:.1f} GB free"))
    try:
        executable = find_ffmpeg()
        checks.append(DoctorCheck("FFmpeg", "PASS", executable))
    except Exception as exc:
        checks.append(
            DoctorCheck("FFmpeg", "FAIL", str(exc), "Install FFmpeg or pip install imageio-ffmpeg")
        )
    checks.append(
        DoctorCheck(
            "Internet",
            "PASS" if hardware.internet else "WARN",
            "reachable" if hardware.internet else "not reachable; local/mock providers still work",
            "Check network or use local providers",
        )
    )
    checks.append(
        DoctorCheck("Runtime", "PASS", f"{hardware.environment}; profile={hardware.profile.value}")
    )
    return checks
