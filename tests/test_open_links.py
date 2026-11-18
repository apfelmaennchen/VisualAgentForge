"""An error that names a web address offers to open it in the person's
browser (a CAPTCHA VAF's server cannot pass)."""

from visual_agent_forge.frontend.components.open_links import urls_in


def test_the_addresses_in_an_error_text():
    text = ("Could not load 'https://www.tandfonline.com/doi/pdf/10.1080/02678373.2025.2483205' "
            "(unreachable, blocked or not HTML). See https://example.org/a.pdf, then https://example.org/a.pdf.")
    assert urls_in(text) == ["https://www.tandfonline.com/doi/pdf/10.1080/02678373.2025.2483205",
                             "https://example.org/a.pdf"]
    assert urls_in("No readable text found.") == [] and urls_in(None) == []
    assert len(urls_in(" ".join(f"https://x.org/{n}" for n in range(9)))) == 5
