"""Werkzeug-Batch ausführen: Deduplizierung, Signaturen und Read-Recovery."""
from __future__ import annotations

import re


def _dedupe_reads(calls):
    # Gleichen read_file-Pfad pro Tool-Batch nur einmal ausfuehren.
    _seen_read_paths = set()
    _deduped_calls = []

    for _call in calls:
        if not isinstance(_call, dict):
            continue

        _call_name = str(
            _call.get("name") or ""
        ).lower()

        _call_args = _call.get("args") or {}

        if _call_name == "read_file":
            _read_path = str(
                _call_args.get("path") or ""
            ).strip().lower()

            if _read_path in _seen_read_paths:
                continue

            _seen_read_paths.add(_read_path)

        _deduped_calls.append(_call)

    calls = _deduped_calls
    return calls


def _record_signatures(calls, signatures, sig_key):
    for call in calls:
        if isinstance(call, dict):
            args = call.get("args")
            signatures.add(sig_key(call.get("name"), args if isinstance(args, dict) else {}))


def _recover_missing_reads(self, calls, executed, run_tools):
    # --------------------------------------------------
    # Missing-file recovery:
    #
    # read_file FAIL
    #   -> Parent-Verzeichnis bestimmen
    #   -> list_dir
    #   -> Ergebnis an naechste LLM-Runde geben
    #
    # Kein blindes Wiederholen desselben read_file.
    # --------------------------------------------------

    _existing_list_paths = {
        str((c.get("args") or {}).get("path") or "").strip().lower()
        for c in calls
        if isinstance(c, dict)
        and str(c.get("name") or "").lower() == "list_dir"
    }

    _recovery_paths = set()
    _recovery_calls = []

    for _item in executed:

        if not isinstance(_item, dict):
            continue

        _tool_name = str(
            _item.get("name") or ""
        ).lower()

        if _tool_name != "read_file":
            continue

        _result = _item.get("result")

        if self._tool_succeeded(_result):
            continue

        _args = _item.get("args") or {}
        _bad_path = str(
            _args.get("path") or ""
        ).strip()

        if isinstance(_result, dict):
            _error_text = str(
                _result.get("error")
                or _result.get("message")
                or _result.get("reply")
                or ""
            )
        else:
            _error_text = str(
                _result or ""
            )

        if not re.search(
            r"(datei\s+nicht\s+gefunden|nicht\s+gefunden|not\s+found|no\s+such\s+file)",
            _error_text,
            re.I,
        ):
            continue

        if not _bad_path:
            _parent = "."
        else:
            _clean_path = _bad_path.rstrip("\\/")

            if re.search(r"[\\/]", _clean_path):
                _parent = re.sub(
                    r"[\\/][^\\/]+$",
                    "",
                    _clean_path,
                ) or "."
            else:
                _parent = "."

        _parent_key = _parent.lower()

        if (
            _parent_key in _existing_list_paths
            or _parent_key in _recovery_paths
        ):
            continue

        _recovery_paths.add(_parent_key)

        _recovery_calls.append({
            "name": "list_dir",
            "args": {
                "path": _parent
            }
        })

    if _recovery_calls:
        _recovery_results = run_tools(
            _recovery_calls,
            self
        )

        executed.extend(
            _recovery_results
        )


def execute_batch(self, calls, signatures, sig_key, run_tools):
    calls = _dedupe_reads(calls)
    executed = run_tools(calls, self)
    _record_signatures(calls, signatures, sig_key)
    _recover_missing_reads(self, calls, executed, run_tools)
    return calls, executed
