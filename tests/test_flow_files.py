"""A form field of type file: an upload or a workbench file goes into the
run's work folder, where the flow's tools read it."""

import pytest

from flow_helpers import make_project
from visual_agent_forge.backend.services.flows.flow_files import take_files

FIELDS = [{"name": "file", "type": "file"}, {"name": "note", "type": "text"}]


def test_an_upload_and_a_picked_file_are_copied_into_the_session(tmp_path):
    project = make_project(tmp_path)
    uploads = tmp_path / "workbench" / "uploads"
    uploads.mkdir(parents=True)
    (uploads / "transkript.txt").write_text("Anna: mache ich", encoding="utf-8")
    values = take_files(project, FIELDS, {"file": "uploads/transkript.txt", "note": "x"}, "flow-a")
    assert values == {"file": "transkript.txt", "note": "x"}
    assert (tmp_path / "workbench" / "flow-a" / "transkript.txt").read_text(encoding="utf-8") == "Anna: mache ich"
    # Another session's file, picked again: a taken name gets a number
    other = tmp_path / "workbench" / "flow-b"
    other.mkdir()
    (other / "transkript.txt").write_text("Ben", encoding="utf-8")
    assert take_files(project, FIELDS, {"file": "flow-b/transkript.txt"}, "flow-a")["file"] == "transkript (2).txt"


def test_a_file_uploaded_into_the_session_stays_and_nothing_outside_is_taken(tmp_path):
    project = make_project(tmp_path)
    session = tmp_path / "workbench" / "flow-a"
    session.mkdir(parents=True)
    (session / "scan.pdf").write_bytes(b"%PDF")
    assert take_files(project, FIELDS, {"file": "scan.pdf"}, "flow-a")["file"] == "scan.pdf"
    (tmp_path / ".env").write_text("SECRET=1", encoding="utf-8")
    for value in ("../.env", "missing.txt", "/etc/passwd"):
        with pytest.raises(ValueError, match="no file"):
            take_files(project, FIELDS, {"file": value}, "flow-a")
    # An empty optional file field is left alone
    assert take_files(project, FIELDS, {"file": None}, "flow-a") == {"file": None}
