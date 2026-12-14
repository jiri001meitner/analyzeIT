"""Testy strážce skillů: workflow rozbitý mimo pushnutý commit."""

from __future__ import annotations

import json

from guard_ci_case import CiCase


class BrokenWorkflowTest(CiCase):
    """Selhání, které na pushnutém commitu nezávisí, konec práce neblokuje."""

    def test_workflow_broken_elsewhere_does_not_block(self) -> None:
        """Workflow, který stejně selhává i u jiných commitů, konec neblokuje."""
        self.set_runs(("completed", "startup_failure"))
        self.push()
        history = self.tmp / "history.json"
        others = [
            {"headSha": f"cizi{i}", "status": "completed", "conclusion": "startup_failure"}
            for i in range(5)
        ]
        history.write_text(json.dumps(others[:4]), encoding="utf-8")
        self.assertEqual(self.session.stop().get("decision"), "block")
        mixed = [*others[:4], {"headSha": "x", "status": "completed", "conclusion": "success"}]
        history.write_text(json.dumps(mixed), encoding="utf-8")
        self.assertEqual(self.session.stop().get("decision"), "block")
        history.write_text(json.dumps(others), encoding="utf-8")
        self.assertFalse(self.session.stop())
