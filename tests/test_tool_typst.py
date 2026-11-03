"""render_typst: the template skill's documents render from their examples,
Typst markup renders, files come in only through path_resolver, errors
reach the model readably, @local packages come from the skill folder."""

import json
import shutil
from pathlib import Path

import pytest

from flow_helpers import make_project
from tool_helpers import workbench  # noqa: F401
from visual_agent_forge.backend.forge.tools import ToolExecutor
from visual_agent_forge.backend.forge.tools.library import typst_tool
from visual_agent_forge.backend.forge.tools.library.typst_tool import render_typst
from visual_agent_forge.config import settings

SKILL = Path(settings.TEMPLATES_DIR) / "skills" / "typst_documents"
TEMPLATES = sorted(p.stem for p in (SKILL / "templates").glob("*.typ") if not p.name.startswith("_"))
SESSION = "s1"


@pytest.fixture
def project(tmp_path, monkeypatch):
    project = make_project(tmp_path)
    project.ensure_directories()
    shutil.copytree(SKILL, Path(project.skills_dir) / "typst_documents")
    monkeypatch.setattr(type(settings), "TYPST_PACKAGE_CACHE", property(lambda self: tmp_path / "typst-cache"))
    return project


def render(project, **args):
    executor = ToolExecutor([render_typst], context={"_project": project, "_session_id": SESSION})
    return executor.execute("render_typst", args)


def out(project, name):
    return Path(project.workbench_dir) / SESSION / name


def test_every_template_has_an_example():
    assert TEMPLATES == ["chart", "cv", "invoice", "letter"]
    for name in TEMPLATES:
        assert (SKILL / "templates" / f"{name}.example.json").is_file(), name


@pytest.mark.parametrize("name", TEMPLATES)
def test_templates_render_their_example(project, name):
    data = json.loads((SKILL / "templates" / f"{name}.example.json").read_text(encoding="utf-8"))
    result = render(project, template=name, data=data, output_name=f"{name}.pdf")
    assert not result.is_error, result
    assert result == f"Rendered workbench/{SESSION}/{name}.pdf."
    assert out(project, f"{name}.pdf").read_bytes().startswith(b"%PDF")


def test_invoice_computes_the_totals(project):
    import pymupdf

    data = {"lang": "en", "number": "7", "items": [{"description": "Work", "quantity": 1.5, "price": 100},
                                                    {"description": "Travel", "quantity": 1, "price": 20.05}],
            "tax_rate": 19}
    assert not render(project, template="invoice", data=data, output_name="i.pdf").is_error
    text = pymupdf.open(out(project, "i.pdf"))[0].get_text()
    # 150 + 20.05 = 170.05 net, 32.31 VAT (32.3095 rounded), 202.36 total
    assert "170.05 EUR" in text and "32.31 EUR" in text and "202.36 EUR" in text


def test_markup_images_and_pages(project):
    import base64

    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
    )
    (Path(project.knowledge_dir) / "logo.png").write_bytes(png)
    source = '= Report\n#image("logo.png", width: 1cm)\nText with *bold*.\n#pagebreak()\nPage two.'
    result = render(project, source=source, files=["logo.png"], output_name="report.png")
    assert not result.is_error, result
    # One PNG per page
    assert out(project, "report-1.png").is_file() and out(project, "report-2.png").is_file()
    assert "(2 pages)" in result


def test_files_outside_the_project_stay_out(project, tmp_path):
    (tmp_path / "secret.txt").write_text("TOP SECRET")
    result = render(project, source='#read("secret.txt")', files=[str(tmp_path / "secret.txt")], output_name="x.pdf")
    assert result.is_error and "not found" in result
    # And Typst itself reads only inside its own temporary root
    result = render(project, source=f'#read("{(tmp_path / "secret.txt").as_posix()}")', output_name="x.pdf")
    assert result.is_error and "TOP SECRET" not in result


def test_errors_are_readable(project):
    result = render(project, source="#table(columns: 2, [a], [b]", output_name="x.pdf")
    assert result.is_error and "Typst could not render the document" in result
    result = render(project, template="brochure", data={}, output_name="x.pdf")
    assert result.is_error and "Templates: chart, cv, invoice, letter." in result
    assert "either 'template'" in render(project, output_name="x.pdf")
    assert ".pdf, .svg or .png" in render(project, source="Hi", output_name="x.docx")


def test_local_packages_come_from_the_skill_folder(project):
    package = Path(project.skills_dir) / "typst_documents" / "packages" / "local" / "stamp" / "0.1.0"
    package.mkdir(parents=True)
    (package / "typst.toml").write_text(
        '[package]\nname = "stamp"\nversion = "0.1.0"\nentrypoint = "lib.typ"\n', encoding="utf-8"
    )
    (package / "lib.typ").write_text('#let stamp(t) = box(stroke: red, inset: 4pt, t)', encoding="utf-8")
    result = render(project, source='#import "@local/stamp:0.1.0": stamp\n#stamp[PAID]', output_name="s.svg")
    assert not result.is_error, result
    assert out(project, "s.svg").read_text(encoding="utf-8").startswith("<svg")


def test_without_the_skill_markup_still_works(tmp_path):
    project = make_project(tmp_path)
    project.ensure_directories()
    assert typst_tool.list_templates(project) == []
    assert not render(project, source="Hello", output_name="h.pdf").is_error
    result = render(project, template="invoice", data={}, output_name="i.pdf")
    assert result.is_error and "no skill 'typst_documents'" in result


def test_the_skills_markup_example_renders(project):
    """The cheat sheet a model copies from must itself be valid Typst."""
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    example = text.split("```typst\n", 1)[1].split("```", 1)[0]
    example = "\n".join(line for line in example.splitlines() if "#image(" not in line)
    result = render(project, source=example, output_name="cheat.pdf")
    assert not result.is_error, result


def test_path_rules_apply_to_files_and_templates(workbench):
    """Files and .typ templates come only from the session's folders and
    knowledge: the usual escapes are refused, and nothing is rendered."""
    from tool_helpers import run_tool

    for path in workbench.escapes():
        result = run_tool(render_typst, workbench.project, source="x", files=[path], output_name="x.pdf")
        assert result.is_error, path
        result = run_tool(render_typst, workbench.project, template=path + ".typ", output_name="x.pdf")
        assert result.is_error, path
    child = Path(workbench.project.workbench_dir) / "s1" / "child"
    assert not (child / "x.pdf").exists()
    # A readable file of the session tree is fine
    assert not run_tool(render_typst, workbench.project, source='#read("c.txt")', files=["c.txt"], output_name="ok.pdf").is_error


def test_templates_take_text_lines_records_and_compute_dates(project):
    """What a flow passes without a script: form text, a table row, due_days."""
    import datetime

    import pymupdf

    invoice = {
        "lang": "de", "number": "7", "tax_rate": 19, "due_days": 14,
        "sender": "Anna Beispiel\nMusterweg 1\n20095 Hamburg",
        "recipient": "Firma Kunde GmbH\nKundenstraße 7\n80331 München",
        "payment_details": "IBAN DE02 1203 0000 0000 2020 51\nSteuernr. 12/345/67890",
        "items": [{"description": "Beratung", "quantity": 2, "price": 100}],
    }
    assert not render(project, template="invoice", data=invoice, output_name="i.pdf").is_error
    text = pymupdf.open(out(project, "i.pdf"))[0].get_text()
    due = (datetime.date.today() + datetime.timedelta(days=14)).strftime("%d.%m.%Y")
    assert datetime.date.today().strftime("%d.%m.%Y") in text and due in text
    assert "Kundenstraße 7" in text and "Steuernr. 12/345/67890" in text and "238,00 EUR" in text

    # A row of a CRM export, German column names, a number as postcode
    record = {"_row": 0, "Ansprechpartner": "Frau Petra Schulz", "Firma": "Schulz Gartenbau",
              "Straße": "Lindenallee 4", "PLZ": 22301, "Ort": "Hamburg", "E-Mail": "p@example.com"}
    letter = {"lang": "de", "sender": "Anna Beispiel\nMusterweg 1\n20095 Hamburg", "recipient": record,
              "subject": "Einladung", "salutation": "Sehr geehrte Frau Schulz,", "body": "Text."}
    assert not render(project, template="letter", data=letter, output_name="l.pdf").is_error
    text = pymupdf.open(out(project, "l.pdf"))[0].get_text()
    lines = [line.strip() for line in text.splitlines()]
    window = lines[lines.index("Frau Petra Schulz"):][:4]
    assert window == ["Frau Petra Schulz", "Schulz Gartenbau", "Lindenallee 4", "22301 Hamburg"]
    assert "September" in text or "Oktober" in text or str(datetime.date.today().year) in text


def test_flows_get_the_file_names_as_data(project):
    executor = ToolExecutor([render_typst], context={"_project": project, "_session_id": SESSION, "_json_output": True})
    result = executor.execute("render_typst", {"source": "A\n#pagebreak()\nB", "output_name": "two.png"})
    assert result.data == {"files": ["two-1.png", "two-2.png"],
                           "paths": [f"workbench/{SESSION}/two-1.png", f"workbench/{SESSION}/two-2.png"]}
