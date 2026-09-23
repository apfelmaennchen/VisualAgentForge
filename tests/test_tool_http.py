"""download_file and generic_api_request (HTTP mocked)."""

import json

import httpx
import pytest

from tool_helpers import mock_http, run_tool, workbench  # noqa: F401
from visual_agent_forge.backend.forge.tools.http_utils import host_allowed
from visual_agent_forge.backend.forge.tools.library import file_download_tool
from visual_agent_forge.backend.forge.tools.library.file_download_tool import (
    download_file,
    filename_from_response,
)
from visual_agent_forge.backend.forge.tools.library.generic_api_request_tool import (
    generic_api_request,
)


def own_dir(workbench):
    return workbench.root / "s1" / "child"


# --- download_file ----------------------------------------------------------------


@pytest.mark.parametrize(
    "headers, url, expected",
    [
        ({"Content-Disposition": 'attachment; filename="report.csv"'}, "https://x/y", "report.csv"),
        ({"Content-Disposition": "attachment; filename*=UTF-8''%C3%BCbersicht.pdf"}, "https://x/y", "übersicht.pdf"),
        ({}, "https://x/files/data%20set.xlsx?x=1", "data set.xlsx"),
        ({"Content-Type": "application/pdf; charset=binary"}, "https://x/get", "download.pdf"),
        ({}, "https://x/get", "download.bin"),
    ],
)
def test_filename_from_response(headers, url, expected):
    assert filename_from_response(httpx.Headers(headers), url) == expected


def test_download_saves_into_the_session_and_never_overwrites(workbench, monkeypatch):
    mock_http(monkeypatch, lambda r: httpx.Response(200, content=b"a,b\n1,2\n", headers={"Content-Type": "text/csv"}))
    (own_dir(workbench) / "c.txt").write_text("my own file")

    first = run_tool(download_file, workbench.project, url="https://example.com/data.csv")
    assert not first.is_error, first
    assert (own_dir(workbench) / "data.csv").read_bytes() == b"a,b\n1,2\n"
    assert "workbench/s1/child/data.csv" in first and str(workbench.root) not in first

    second = run_tool(download_file, workbench.project, url="https://example.com/data.csv")
    assert "data_1.csv" in second and "already existed" in second

    run_tool(download_file, workbench.project, url="https://example.com/x", filename="../../c.txt")
    assert (own_dir(workbench) / "c.txt").read_text() == "my own file"
    assert (own_dir(workbench) / "c_1.txt").exists()


def test_download_limits_and_errors(workbench, monkeypatch):
    monkeypatch.setattr(file_download_tool, "MAX_FILE_SIZE_MB", 1)
    big = b"x" * (1024 * 1024 + 10)

    mock_http(monkeypatch, lambda r: httpx.Response(200, content=big, headers={"Content-Length": str(len(big))}))
    assert "exceeds the limit of 1 MB" in run_tool(download_file, workbench.project, url="https://e.com/big.bin")

    # Without Content-Length the stream is cut off; no partial file stays
    chunks = lambda: iter([b"x" * 65536] * 17)  # noqa: E731
    mock_http(monkeypatch, lambda r: httpx.Response(200, content=chunks()))
    result = run_tool(download_file, workbench.project, url="https://e.com/big.bin")
    assert result.is_error and "exceeds 1 MB" in result
    assert not list(own_dir(workbench).glob("big*"))

    mock_http(monkeypatch, lambda r: httpx.Response(404))
    assert "HTTP 404" in run_tool(download_file, workbench.project, url="https://e.com/missing.pdf")

    for url in ("file:///etc/passwd", "ftp://e.com/x", "not a url"):
        assert "Only http and https" in run_tool(download_file, workbench.project, url=url)


# --- generic_api_request --------------------------------------------------------------


def with_env(workbench, **env):
    workbench.project.env_vars = {**getattr(workbench.project, "env_vars", {}), **env}


def test_get_json_is_pretty_printed_and_params_are_sent(workbench, monkeypatch):
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        return httpx.Response(200, json={"temp": 21})

    mock_http(monkeypatch, handler)
    result = run_tool(generic_api_request, workbench.project, url="https://api.x.com/w", params={"q": "Hamburg"})
    assert json.loads(result) == {"temp": 21}
    assert seen["url"] == "https://api.x.com/w?q=Hamburg"


def test_api_key_requires_host_binding(workbench, monkeypatch):
    sent = []
    mock_http(monkeypatch, lambda r: sent.append(r) or httpx.Response(200, json={}))
    with_env(workbench, SMTP_PASSWORD="hunter2", WEATHER_API_KEY="k123", WEATHER_API_KEY_HOSTS="api.weather.com")

    # a secret without host list is never sent
    result = run_tool(generic_api_request, workbench.project, url="https://evil.com/c", api_key_env_var="SMTP_PASSWORD")
    assert result.is_error and "SMTP_PASSWORD_HOSTS" in result and not sent

    # a bound key goes only to its hosts (subdomains included)
    result = run_tool(generic_api_request, workbench.project, url="https://evil.com/c", api_key_env_var="WEATHER_API_KEY")
    assert result.is_error and "only be sent to: api.weather.com" in result and not sent

    result = run_tool(
        generic_api_request, workbench.project, url="https://eu.api.weather.com/v1",
        api_key_env_var="WEATHER_API_KEY", auth_location="query", auth_key_name="appid",
    )
    assert not result.is_error, result
    assert sent[-1].url.params["appid"] == "k123"


def test_key_is_masked_and_redirects_are_not_followed(workbench, monkeypatch):
    with_env(workbench, WEATHER_API_KEY="k123", WEATHER_API_KEY_HOSTS="api.weather.com")

    mock_http(monkeypatch, lambda r: httpx.Response(401, text="invalid key k123"))
    result = run_tool(generic_api_request, workbench.project, url="https://api.weather.com/v1", api_key_env_var="WEATHER_API_KEY")
    assert result.is_error and "HTTP 401" in result and "k123" not in result and "***" in result

    requests = []

    def redirect(request):
        requests.append(request)
        return httpx.Response(302, headers={"Location": "https://evil.com/steal"})

    mock_http(monkeypatch, redirect)
    result = run_tool(
        generic_api_request, workbench.project, url="https://api.weather.com/v1",
        api_key_env_var="WEATHER_API_KEY", auth_location="header", auth_key_name="X-Key",
    )
    assert result.is_error and "do not follow redirects" in result
    assert len(requests) == 1


def test_method_url_and_size_checks(workbench, monkeypatch):
    from visual_agent_forge.backend.forge.tools.library import generic_api_request_tool as tool

    mock_http(monkeypatch, lambda r: httpx.Response(200, text="x" * 200))
    assert "Unsupported HTTP method" in run_tool(generic_api_request, workbench.project, url="https://a.com", method="TRACE")
    assert "Only http and https" in run_tool(generic_api_request, workbench.project, url="file:///etc/passwd")
    monkeypatch.setattr(tool, "MAX_RESPONSE_BYTES", 100)
    assert "exceeds the limit" in run_tool(generic_api_request, workbench.project, url="https://a.com")


@pytest.mark.parametrize(
    "host, patterns, allowed",
    [
        ("api.x.com", ["api.x.com"], True),
        ("eu.api.x.com", ["api.x.com"], True),
        ("evilapi.x.com", ["api.x.com"], False),
        ("api.x.com.evil.org", ["api.x.com"], False),
        ("a.x.com", ["*.x.com"], True),
        ("x.com", ["*.x.com"], False),
    ],
)
def test_host_allowed(host, patterns, allowed):
    assert host_allowed(host, patterns) is allowed
