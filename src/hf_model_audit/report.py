"""検査結果（Finding）の集計と出力。"""
from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field
from typing import Any

SEVERITIES = ("INFO", "OK", "WARN", "CRITICAL")
_RANK = {s: i for i, s in enumerate(SEVERITIES)}

EXIT_OK = 0
EXIT_WARN = 1
EXIT_CRITICAL = 2
EXIT_ERROR = 3


@dataclass
class Finding:
    severity: str
    check: str
    title: str
    detail: str = ""
    evidence: list[str] = field(default_factory=list)
    target: str = ""

    def __post_init__(self) -> None:
        if self.severity not in _RANK:
            raise ValueError(f"unknown severity: {self.severity}")


@dataclass
class Report:
    command: str
    target: str
    findings: list[Finding] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)

    def add(self, severity: str, check: str, title: str, detail: str = "",
            evidence: list[str] | None = None, target: str = "") -> Finding:
        f = Finding(severity, check, title, detail, list(evidence or []), target)
        self.findings.append(f)
        return f

    def extend(self, findings: list[Finding]) -> None:
        self.findings.extend(findings)

    @property
    def worst(self) -> str:
        worst = "OK"
        for f in self.findings:
            if _RANK[f.severity] > _RANK[worst]:
                worst = f.severity
        return worst

    def exit_code(self) -> int:
        return {"CRITICAL": EXIT_CRITICAL, "WARN": EXIT_WARN}.get(self.worst, EXIT_OK)

    def to_dict(self) -> dict[str, Any]:
        return {
            "command": self.command,
            "target": self.target,
            "verdict": self.worst,
            "findings": [asdict(f) for f in self.findings],
            "extra": self.extra,
        }


_COLORS = {
    "CRITICAL": "\033[1;31m",
    "WARN": "\033[33m",
    "OK": "\033[32m",
    "INFO": "\033[36m",
}
_RESET = "\033[0m"


def _use_color(stream) -> bool:
    if os.environ.get("NO_COLOR"):
        return False
    return hasattr(stream, "isatty") and stream.isatty()


def render_text(report: Report, stream=None, color: bool | None = None,
                verbose: bool = False) -> None:
    stream = stream or sys.stdout
    if color is None:
        color = _use_color(stream)

    def c(sev: str, text: str) -> str:
        return f"{_COLORS[sev]}{text}{_RESET}" if color else text

    print(f"== hf-model-audit {report.command}: {report.target}", file=stream)
    order = sorted(report.findings, key=lambda f: -_RANK[f.severity])
    for f in order:
        if f.severity == "INFO" and not verbose and f.check not in _ALWAYS_SHOW_INFO:
            continue
        head = f"[{c(f.severity, f.severity)}] {f.title}"
        if f.target and f.target != report.target:
            head += f"  ({f.target})"
        print(head, file=stream)
        if f.detail:
            for line in f.detail.splitlines():
                print(f"    {line}", file=stream)
        for ev in f.evidence[:20]:
            print(f"    - {ev}", file=stream)
        if len(f.evidence) > 20:
            print(f"    ... 他 {len(f.evidence) - 20} 件", file=stream)
    counts = {s: sum(1 for f in report.findings if f.severity == s) for s in SEVERITIES}
    print(
        f"-- 判定: {c(report.worst, report.worst)}  "
        f"(CRITICAL {counts['CRITICAL']} / WARN {counts['WARN']} / OK {counts['OK']} / INFO {counts['INFO']})",
        file=stream,
    )
    if report.worst != "OK":
        print("   ※ 自動判定は補助です。テンプレートは全文を読んで判断してください (--show-template)。",
              file=stream)


# INFO だが常に表示したいもの（判断材料として重要）
_ALWAYS_SHOW_INFO = {"repo.popularity", "repo.hf_scan", "gguf.summary", "repo.summary"}


def render_json(report: Report | list[Report], stream=None) -> None:
    stream = stream or sys.stdout
    if isinstance(report, list):
        data: Any = [r.to_dict() for r in report]
    else:
        data = report.to_dict()
    json.dump(data, stream, ensure_ascii=False, indent=2)
    stream.write("\n")
