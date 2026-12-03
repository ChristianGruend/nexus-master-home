"""Agent-Loop: fehlende Dateien werden ohne wiederholte Recovery behandelt."""
import json
from collections import Counter

from nexus.master import controller as controller_module
from nexus.master.controller import MasterController


class _ScriptedLLM:
    def __init__(self, responses):
        self.responses = iter(responses)

    def chat(self, messages, **kwargs):
        return {"success": True, "reply": next(self.responses, "Fertig."), "model": "fake"}


def test_missing_read_only_lists_parent_once(monkeypatch, tmp_path):
    ctrl = MasterController()
    missing = f"workspace/files/{tmp_path.name}/does-not-exist.txt"
    reply = "<tool_call>" + json.dumps({"name": "read_file", "args": {"path": missing}}) + "</tool_call>"
    monkeypatch.setattr(ctrl, "llm", _ScriptedLLM([reply, "Fertig."]))
    monkeypatch.setattr(ctrl, "_task_state_path", lambda: tmp_path / "state.json")
    monkeypatch.setattr(ctrl, "_act", lambda *args, **kwargs: None)
    counts = Counter()
    original = controller_module.run_tools

    def counting(calls, owner):
        counts.update(str(call["name"]) for call in calls)
        return original(calls, owner)

    monkeypatch.setattr(controller_module, "run_tools", counting)
    list(ctrl._agent_execute_stream("Prüfe die Datei " + missing, [], "build", []))
    assert counts["read_file"] == 1
    assert counts["list_dir"] == 1
