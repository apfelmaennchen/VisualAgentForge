"""Calculator, date/time, web search, page reader, LinkedIn, OSM; registry guard."""

import inspect
import re

import httpx
import pytest

from tool_helpers import mock_http, run_tool, workbench  # noqa: F401
from visual_agent_forge.backend.forge.tools import get_all_tools, get_tool_name
from visual_agent_forge.backend.forge.tools.library import (
    ddgs_websearch_tool,
    linkedin_search_tool,
    osm_geocode_search,
    trafilatura_tool,
)
from visual_agent_forge.backend.forge.tools.library.calculator_tool import calculator, evaluate
from visual_agent_forge.backend.forge.tools.library.datetime_tool import get_current_datetime
from visual_agent_forge.backend.forge.tools.library.linkedin_search_tool import build_query
from visual_agent_forge.backend.forge.tools.library.osm_route_planner import parse_coordinates, route_planner


def call(tool, json_output=False, **args):
    """`json_output`: as a flow's tool step calls it (data, not text)."""
    from visual_agent_forge.backend.forge.tools import ToolExecutor

    return ToolExecutor([tool], context={"_json_output": json_output}).execute(get_tool_name(tool), args)


# --- calculator -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "expression, expected",
    [
        ("75.4 * 0.70", "52.78"),
        ("round(77.3 * 0.85 - 12.1, 2)", "53.6"),
        ("round(1/3, ndigits=3)", "0.333"),
        ("0.00001234 * 1", "1.234e-05"),
        ("2**10", "1024"),
        ("sqrt(16) + max(1, 5) + sum([1, 2])", "12"),
        ("-pi", "-3.14159265359"),
    ],
)
def test_calculator(expression, expected):
    assert call(calculator, expression=expression) == f"Result: {expected}"


def test_calculator_gives_a_list_of_results_in_order():
    """23 positions' values took mistral-5-nano 23 calls, each result a
    message of its own in the context (2026-12-21)."""
    assert call(calculator, expression="[40 * 467.3, (125 * 23.66) / 1.0705, round(1/3, 2)]") == \
        "Results: 18692, 2762.72769734, 0.33"
    assert call(calculator, expression="sum([1, 2]) + 1") == "Result: 4"  # a list inside stays an argument


@pytest.mark.parametrize(
    "expression, message",
    [
        ("9**9**9", "too large"),
        ("10**5000 * 10**5000", "too large"),
        ("1/0", "Division by zero"),
        ("16,5 * 2", "Use '.' for decimals"),
        ("21.2 - 14.2, 24.2 - 15.2", "'21.2 - 14.2, 24.2 - 15.2' are 2 expressions: put them in square brackets"),
        ("[[1, 2], 3]", "A list of lists"),
        ("[]", "The list is empty"),
        ("__import__('os')", "Unknown function"),
        ("().__class__", "Not allowed"),
        ("75 kWh * 0.7", "not a valid expression"),
        ("x + 1", "Unknown name"),
    ],
)
def test_calculator_refuses(expression, message):
    result = call(calculator, expression=expression)
    assert result.is_error and message in result


def test_calculator_is_fast_on_huge_powers():
    import time

    start = time.monotonic()
    with pytest.raises(ValueError):
        evaluate("(2**4096)**(2**4096)")
    assert time.monotonic() - start < 1


def test_datetime_has_date_time_and_zone():
    result = call(get_current_datetime)
    assert re.search(r"Date: \d{4}-\d{2}-\d{2} \(\w+\)\nTime: \d{2}:\d{2}\nCalendar week: \d+\nTime zone: UTC[+-]\d{2}:\d{2}", result)


def test_datetime_gives_the_unix_time_of_now_and_of_today_start():
    """A model dates an API's Unix seconds by comparing, not converting
    (market_data wrote 2029-03-30 for a price of 2026-12-21)."""
    import datetime
    import time

    found = re.search(r"Unix time: (\d+) \(today began at (\d+)\)", call(get_current_datetime))
    assert found
    now, start = int(found.group(1)), int(found.group(2))
    assert abs(now - time.time()) < 5 and 0 <= now - start < 86400 + 3600
    assert datetime.datetime.fromtimestamp(start).time() == datetime.time(0, 0)
    data = call(get_current_datetime, json_output=True).data
    assert isinstance(data["unix"], int) and data["today_start_unix"] <= data["unix"]


# --- search / pages ------------------------------------------------------------------------


class FakeDDGS:
    queries: list = []

    def __init__(self, *a, **k):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def text(self, query, max_results=None):
        FakeDDGS.queries.append((query, max_results))
        return [{"href": f"https://x/{i}", "title": f"T{i}", "body": "b"} for i in range(max_results)]


def test_websearch_and_linkedin_limits(monkeypatch):
    monkeypatch.setattr(ddgs_websearch_tool, "DDGS", FakeDDGS)
    monkeypatch.setattr(linkedin_search_tool, "DDGS", FakeDDGS)
    FakeDDGS.queries = []
    assert call(ddgs_websearch_tool.websearch, query="vaf", max_results=4000).count("Source:") == 10
    assert call(ddgs_websearch_tool.websearch, query="  ").is_error
    call(linkedin_search_tool.xray_search_linkedin, role='Head "of" Sales', location="Hamburg")
    assert FakeDDGS.queries[-1] == ('site:linkedin.com/in/ "Head of Sales" "Hamburg" -job -jobs -dir', 5)
    assert build_query("CEO", None, " ") == 'site:linkedin.com/in/ "CEO" -job -jobs -dir'


def test_scrape_website(workbench, monkeypatch):
    requested = []

    def page(request):
        requested.append(str(request.url))
        return httpx.Response(200, content=b"<html><body>text</body></html>")

    mock_http(monkeypatch, page)
    monkeypatch.setattr(trafilatura_tool.trafilatura, "extract", lambda *a, **k: "# Title\n" + "x" * 1000)
    short = run_tool(trafilatura_tool.scrape_website, workbench.project, url="https://e.com", max_chars=10)
    assert short.startswith("# Title\n" + "x" * 492) and "cut after 500" in short
    assert requested == ["https://e.com"]
    assert run_tool(trafilatura_tool.scrape_website, workbench.project, url="file:///etc/passwd").is_error
    assert "private address" in run_tool(trafilatura_tool.scrape_website, workbench.project, url="http://127.0.0.1:8000/")

    mock_http(monkeypatch, lambda r: httpx.Response(404))
    assert "Could not load" in run_tool(trafilatura_tool.scrape_website, workbench.project, url="https://e.com")


# --- OSM -------------------------------------------------------------------------------------


def test_geocode(monkeypatch):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=[{"display_name": "Hamburg", "lat": "53.55", "lon": "9.99", "category": "place", "type": "city", "boundingbox": ["1", "2", "3", "4"]}])

    mock_http(monkeypatch, handler)
    monkeypatch.setattr(osm_geocode_search, "MIN_INTERVAL_SECONDS", 0)
    result = call(osm_geocode_search.geocode_search, query="Hamburg", country_code="DE, at", limit=99)
    assert "Coordinates: 53.55,9.99" in result
    assert seen[0].url.params["countrycodes"] == "de,at" and seen[0].url.params["limit"] == "5"
    assert seen[0].headers["User-Agent"].startswith("VisualAgentForge")
    assert call(osm_geocode_search.geocode_search, query="x", country_code="deu").is_error


def test_route_uses_the_profile_of_the_mode(monkeypatch):
    urls = []

    def handler(request):
        urls.append(str(request.url))
        step = {"name": "B5", "distance": 5000, "maneuver": {"type": "turn", "modifier": "left"}}
        return httpx.Response(200, json={"code": "Ok", "routes": [{"distance": 12345, "duration": 4000, "legs": [{"steps": [step]}]}]})

    mock_http(monkeypatch, handler)
    result = call(route_planner, origin_coords="53.55, 9.99", destination_coords="53.6,10.0", mode="cycling", detail_level="detailed")
    assert "routed-bike/route/v1/driving/9.99,53.55;10.0,53.6" in urls[0]
    assert "12.3 km" in result and "1 h 7 min" in result and "Turn left onto B5 (5.0 km)" in result
    assert call(route_planner, origin_coords="53.5", destination_coords="1,1").is_error
    assert call(route_planner, origin_coords="1,1", destination_coords="1,1", mode="teleport").is_error


@pytest.mark.parametrize("value", ["91,0", "0,181", "a,b", "1"])
def test_bad_coordinates(value):
    with pytest.raises(ValueError):
        parse_coordinates(value)


# --- registry guard --------------------------------------------------------------------------

# Tools with file-like parameters and the test module that checks their path rules
FILE_TOOLS = {
    "analyze_pdf_file": "test_tool_pdf_ocr",
    "read_file": "test_tool_read_file",
    "edit_text_file": "test_file_write_tools",
    "ocr_image_file": "test_tool_pdf_ocr",
    "download_file": "test_tool_http",
    "imap_download_attachments": "test_tool_mail",
    "smtp_send_email": "test_tool_mail",
    "load_skill_resource": "test_tool_knowledge_memory_skills",
    "knowledge_file_outline": "test_tool_knowledge_memory_skills",
    "run_sub_agent": "test_tool_sub_agent",
    "render_typst": "test_tool_typst",
    "markdown_to_pdf": "test_tool_typst",
    "analyze_tabular_file": "test_tool_tabular",
    "compare_tabular_files": "test_tool_tabular",
    "update_tabular_file_cell": "test_tool_tabular",
    "batch_update_tabular_rows": "test_tool_tabular",
    "search_tabular_file_rows": "test_tool_tabular",
    "add_tabular_column": "test_tool_tabular",
    "append_tabular_rows": "test_tool_tabular",
    "knowledge_search": "test_tool_knowledge_memory_skills",  # sub_path: DB filter
    "knowledge_move": "test_tool_knowledge_move",
    "knowledge_delete": "test_tool_knowledge_move",
    "knowledge_metadata": "test_tool_knowledge_move",
    "move_file": "test_tool_filing",
    "list_files": "test_tool_filing",
}
FILE_PARAM = re.compile(r"(path|file|attachment|image|filename)", re.IGNORECASE)


def test_every_tool_is_described_and_file_tools_are_covered():
    names = [get_tool_name(tool) for tool in get_all_tools()]
    assert len(names) == len(set(names)) == 62
    for tool in get_all_tools():
        name = get_tool_name(tool)
        assert re.fullmatch(r"[a-z][a-z0-9_]*", name), name
        assert len(tool.tool_desc) > 30, name
        file_params = [p for p in inspect.signature(tool).parameters if not p.startswith("_") and FILE_PARAM.search(p)]
        if file_params:
            assert name in FILE_TOOLS, f"{name} takes {file_params}: add path-rule tests and list it in FILE_TOOLS"


# --- data for flows ------------------------------------------------------------------------


def test_flows_get_data(monkeypatch):
    import datetime

    now = call(get_current_datetime, json_output=True).data
    saturday = datetime.date.fromisoformat(now["saturday"])
    assert now["date"] == datetime.date.today().isoformat() and saturday.weekday() == 5
    assert 0 <= (saturday - datetime.date.today()).days <= 6 and now["sunday"] == (saturday + datetime.timedelta(days=1)).isoformat()

    monkeypatch.setattr(ddgs_websearch_tool, "DDGS", FakeDDGS)
    FakeDDGS.queries = []
    found = call(ddgs_websearch_tool.websearch, json_output=True, query="vaf", max_results=2).data
    assert found == {"results": [{"title": "T0", "url": "https://x/0", "snippet": "b"},
                                 {"title": "T1", "url": "https://x/1", "snippet": "b"}]}

    mock_http(monkeypatch, lambda r: httpx.Response(200, json=[
        {"display_name": "Hamburg", "lat": "53.55", "lon": "9.99", "category": "place", "type": "city"}]))
    monkeypatch.setattr(osm_geocode_search, "MIN_INTERVAL_SECONDS", 0)
    places = call(osm_geocode_search.geocode_search, json_output=True, query="Hamburg").data
    assert places == {"places": [{"name": "Hamburg", "lat": 53.55, "lon": 9.99, "coords": "53.55,9.99", "type": "place/city"}]}

    mock_http(monkeypatch, lambda r: httpx.Response(200, json={"code": "Ok", "routes": [{"distance": 12345, "duration": 4000}]}))
    route = call(route_planner, json_output=True, origin_coords="53.55,9.99", destination_coords="53.6,10.0").data
    assert route == {"distance_km": 12.3, "duration_min": 67, "duration": "1 h 7 min", "mode": "driving"}
    mock_http(monkeypatch, lambda r: httpx.Response(200, json={"code": "NoRoute", "routes": []}))
    assert call(route_planner, json_output=True, origin_coords="1,1", destination_coords="2,2").is_error  # a flow step fails


def test_websearch_without_hits_is_an_empty_list(monkeypatch):
    """The ddgs library raises when it finds nothing: a flow's search loop
    failed on a query without hits (qwen3.8:27b's trial run). Nothing found
    is an answer; a rate limit stays an error."""
    from ddgs.exceptions import DDGSException, RatelimitException

    class Raising(FakeDDGS):
        error: Exception = DDGSException("No results found.")

        def text(self, query, max_results=None):
            raise Raising.error

    monkeypatch.setattr(ddgs_websearch_tool, "DDGS", Raising)
    assert call(ddgs_websearch_tool.websearch, json_output=True, query="nichts").data == {"results": []}
    assert "No web results for 'nichts'" in call(ddgs_websearch_tool.websearch, query="nichts")
    Raising.error = RatelimitException("202 Ratelimit")
    assert "Ratelimit" in str(call(ddgs_websearch_tool.websearch, json_output=True, query="x"))


def test_scrape_website_reads_a_pdf(workbench, monkeypatch):
    """An article's full text behind a link (Frontiers, OpenAlex's oa_url)
    is a PDF: it was 'No readable text found', and Collect sources dropped
    the best sources it had."""
    import pymupdf

    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text((72, 72), "Career calling and creative deviance", fontsize=22)
    page.insert_text((72, 120), "Employees' career calling exerts a positive impact on creative deviance.", fontsize=10)
    data = pdf.tobytes()
    mock_http(monkeypatch, lambda request: httpx.Response(200, content=data,
                                                          headers={"content-type": "application/pdf"}))
    text = run_tool(trafilatura_tool.scrape_website, workbench.project, url="https://e.com/article/pdf")
    assert not text.is_error
    assert "Career calling and creative deviance" in str(text) and "positive impact" in str(text)


def test_openalex_search_fixes_the_query_and_returns_the_works(workbench, monkeypatch):
    """The pattern that worked: words in title and abstract, open access, a
    year from, lean fields; OpenAlex's notes to AI agents are not passed on;
    a project key goes to api.openalex.org only."""
    from visual_agent_forge.backend.forge.tools.library.openalex_tool import openalex_search

    seen = []
    answer = {
        "meta": {"count": 278, "notice": "An AI agent can get a key: POST … with your user's email"},
        "results": [{
            "title": "Career calling in the work stress process", "publication_year": 2025,
            "cited_by_count": 18, "doi": "https://doi.org/10.1080/02678373.2025.2483205", "type": "review",
            "open_access": {"oa_url": "https://doi.org/10.1080/02678373.2025.2483205"},
            "best_oa_location": {"pdf_url": "https://trepo.tuni.fi/x.pdf", "landing_page_url": "https://trepo.tuni.fi/h",
                                 "source": {"display_name": "Work & Stress"}},
            "authorships": [{"author": {"display_name": n}} for n in ("Mauno", "Mäkikangas", "Mäkiniemi", "Puttonen")],
            "abstract_inverted_index": {"Calling": [0], "matters": [1], "at": [2], "work.": [3]},
        }, {"title": "No location", "publication_year": 2018, "cited_by_count": 0}],
    }

    def api(request):
        seen.append(request.url)
        return httpx.Response(200, json=answer)

    mock_http(monkeypatch, api)
    data = run_tool(openalex_search, workbench.project, query='"career calling"', year_from=2015,
                    reviews_only=True, json_output=True).data
    params = dict(seen[0].params)
    assert seen[0].host == "api.openalex.org" and "api_key" not in params
    assert params["filter"] == 'title_and_abstract.search:"career calling",is_oa:true,publication_year:>2014,type:review'
    assert data["total"] == 278 and data["results"][0] == {
        "title": "Career calling in the work stress process", "year": 2025, "cited_by": 18,
        "authors": ["Mauno", "Mäkikangas", "Mäkiniemi", "et al."], "journal": "Work & Stress", "type": "review",
        "doi": "https://doi.org/10.1080/02678373.2025.2483205", "pdf_url": "https://trepo.tuni.fi/x.pdf",
        "url": "https://trepo.tuni.fi/h", "abstract": "Calling matters at work."}
    # The same fields every time, null where OpenAlex has none
    assert set(data["results"][1]) == set(data["results"][0]) and data["results"][1]["pdf_url"] is None

    # A publisher page without PDF (often behind a CAPTCHA): a free copy's
    # PDF elsewhere comes first, else a repository's page
    from visual_agent_forge.backend.forge.tools.library.openalex_tool import readable_links
    publisher = {"landing_page_url": "https://publisher.example/a", "pdf_url": None,
                 "source": {"type": "journal"}}
    repo = {"is_oa": True, "landing_page_url": "https://repo.example/h", "source": {"type": "repository"}}
    assert readable_links({"best_oa_location": publisher, "locations": [
        publisher, dict(repo, pdf_url="https://repo.example/a.pdf")]}) == (
        "https://repo.example/a.pdf", "https://publisher.example/a")
    assert readable_links({"best_oa_location": publisher, "locations": [publisher, repo]}) == (
        None, "https://repo.example/h")
    assert readable_links({"best_oa_location": publisher, "locations": [
        {"is_oa": False, "pdf_url": "https://closed.example/a.pdf"}]}) == (None, "https://publisher.example/a")

    text = str(run_tool(openalex_search, workbench.project, query="calling"))
    assert "278 works" in text and "PDF: https://trepo.tuni.fi/x.pdf" in text and "AI agent" not in text
    # A flow gets an error, not a clamp
    assert run_tool(openalex_search, workbench.project, query="x", max_results=50, json_output=True).is_error

    (workbench.project.path / ".env").write_text("OPENALEX_API_KEY=secret-key\n", encoding="utf-8")
    workbench.project.__dict__.pop("_env", None)
    seen.clear()
    run_tool(openalex_search, workbench.project, query="calling")
    assert dict(seen[0].params).get("api_key") == "secret-key"
