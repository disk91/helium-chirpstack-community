"""Markdown report generator — shared by export and import scripts."""
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

logger = logging.getLogger(__name__)

STATUS_OK = "✅"
STATUS_WARN = "⚠️"
STATUS_ERR = "❌"
STATUS_SKIP = "⏭️"


@dataclass
class ReportEntry:
    entity_type: str      # "tenant", "application", "device_profile", "device", "multicast"
    name: str
    id: str
    status: str           # OK / WARN / ERR / SKIP
    details: str = ""


class MarkdownReport:
    """
    Tracks export/import progress and writes a markdown report file.
    Progress lines are printed to stdout in real time.
    """

    def __init__(self, server: str, operation: str = "Export"):
        self.server = server
        self.operation = operation
        self.started_at = datetime.now(timezone.utc)
        self._sections: List[dict] = []          # list of {heading, entries: [ReportEntry]}
        self._current_heading: Optional[str] = None
        self._current_entries: List[ReportEntry] = []
        self._totals = {"ok": 0, "warn": 0, "err": 0, "skip": 0}

    # --- section management ---

    def section(self, heading: str) -> None:
        """Start a new section (e.g., tenant or application heading)."""
        if self._current_heading is not None:
            self._sections.append({
                "heading": self._current_heading,
                "entries": self._current_entries,
            })
        self._current_heading = heading
        self._current_entries = []
        print(f"\n  {heading}")

    def _flush(self) -> None:
        if self._current_heading is not None:
            self._sections.append({
                "heading": self._current_heading,
                "entries": self._current_entries,
            })
            self._current_heading = None
            self._current_entries = []

    # --- entry recording ---

    def ok(self, entity_type: str, name: str, id_: str, details: str = "") -> None:
        self._add(entity_type, name, id_, STATUS_OK, details)
        self._totals["ok"] += 1

    def warn(self, entity_type: str, name: str, id_: str, details: str = "") -> None:
        self._add(entity_type, name, id_, STATUS_WARN, details)
        self._totals["warn"] += 1

    def error(self, entity_type: str, name: str, id_: str, details: str = "") -> None:
        self._add(entity_type, name, id_, STATUS_ERR, details)
        self._totals["err"] += 1

    def skip(self, entity_type: str, name: str, id_: str, details: str = "") -> None:
        self._add(entity_type, name, id_, STATUS_SKIP, details)
        self._totals["skip"] += 1

    def _add(self, entity_type: str, name: str, id_: str, status: str, details: str) -> None:
        entry = ReportEntry(entity_type, name, id_, status, details)
        self._current_entries.append(entry)
        label = f"[{entity_type}] {status} {name}"
        if id_:
            label += f" ({id_[:16]}{'…' if len(id_) > 16 else ''})"
        if details:
            label += f" — {details}"
        print(f"    {label}")

    # --- render ---

    def render(self) -> str:
        self._flush()
        lines = [
            f"# {self.operation} Report",
            "",
            f"**Server:** {self.server}  ",
            f"**Date:** {self.started_at.strftime('%Y-%m-%d %H:%M:%S UTC')}  ",
            f"**Summary:** {self._totals['ok']} ok · "
            f"{self._totals['warn']} warnings · "
            f"{self._totals['err']} errors · "
            f"{self._totals['skip']} skipped",
            "",
        ]

        for section in self._sections:
            lines.append(f"## {section['heading']}")
            lines.append("")
            if not section["entries"]:
                lines.append("*(no entries)*")
                lines.append("")
                continue

            # Group entries by entity_type for cleaner tables
            by_type: dict = {}
            for entry in section["entries"]:
                by_type.setdefault(entry.entity_type, []).append(entry)

            for etype, entries in by_type.items():
                lines.append(f"### {etype.replace('_', ' ').title()}")
                lines.append("")
                lines.append("| Name | ID | Status | Details |")
                lines.append("|------|----|--------|---------|")
                for e in entries:
                    id_short = (e.id[:20] + "…") if len(e.id) > 20 else e.id
                    details = e.details.replace("|", "\\|")
                    lines.append(f"| {e.name} | `{id_short}` | {e.status} | {details} |")
                lines.append("")

        return "\n".join(lines)

    def write(self, path: Path) -> None:
        self._flush()
        content = self.render()
        path.write_text(content, encoding="utf-8")
        print(f"\n  Report written: {path}")

    def print_summary(self) -> None:
        print(
            f"\n  {'─' * 40}\n"
            f"  {self.operation} complete — "
            f"{self._totals['ok']} ok, "
            f"{self._totals['warn']} warnings, "
            f"{self._totals['err']} errors, "
            f"{self._totals['skip']} skipped"
        )

    @property
    def has_errors(self) -> bool:
        return self._totals["err"] > 0
