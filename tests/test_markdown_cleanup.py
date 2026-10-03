"""What the knowledge index leaves out of converted documents: link URLs,
footnote marks, markup, running headers and footers; bold lines become
headings. Cases from a Wikipedia article printed to PDF."""

from visual_agent_forge.backend.services.knowledge.markdown_cleanup import clean, clean_pdf


def test_links_become_their_text():
    text = ("war die fünfte [bemannte Raumfahrtmission des](https://de.wikipedia.org/wiki/Bemannte_Raumfahrt) "
            "<u>[Apollo-Programms](https://de.wikipedia.org/wiki/Apollo-Programm)</u> und "
            "<u>[Prismen](https://de.wikipedia.org/wiki/Prisma_(Optik))</u> ~~<u>u</u>~~")
    assert clean(text) == "war die fünfte bemannte Raumfahrtmission des Apollo-Programms und Prismen u"
    assert clean("![Foto](bild.png) und [![Crew](https://x/crew.jpg?a=1)](https://x/File:Crew.jpg)") == "Foto und Crew"



def test_links_with_a_title_become_their_text_and_neighbours_keep_a_space():
    """HTML conversions and web clippings write the link's title; two links
    back to back lost their space in the conversion."""
    text = ('5 kg [Hydrazin](https://de.wikipedia.org/wiki/Hydrazin "Hydrazin") für den '
            '[Titan](https://de.wikipedia.org/wiki/Titan_(Mond) "Titan (Mond)"), a '
            '[catadioptric](https://en.wikipedia.org/wiki/Catadioptric "Catadioptric")'
            '[cassegrain](https://en.wikipedia.org/wiki/Cassegrain_reflector "Cassegrain reflector") telescope')
    assert clean(text) == "5 kg Hydrazin für den Titan, a catadioptric cassegrain telescope"


def test_footnote_marks_go_other_superscripts_keep_their_text():
    assert clean("in Hanau <sup><u>[25][26]</u></sup> unter") == "in Hanau  unter"
    assert clean("erkennen.<sup>[16]</sup> Auf") == "erkennen. Auf"
    assert clean("100 m<sup>2</sup> Fläche") == "100 m2 Fläche"
    assert clean("the cosmos.[[1]](https://en.wikipedia.org/wiki/X#cite_note-planet-soc-1)[[2]](https://y#c-2) Next") \
        == "the cosmos. Next"


def test_running_headers_and_footers_go():
    pages = [
        f"29.09.26, 23:55 Apollo 11 – Wikipedia\n\n# Part {n}\n\nSection text {n}.\n\nRow {n}: 12 EUR\n\n"
        f"More text on page {n}.\n\n"
        f"https://de.wikipedia.org/w/index.php?title=Apollo_11&printable=yes {n}/10"
        for n in range(1, 11)
    ]
    pages[4] = "29.09.26, 23:55 Apollo 11 – Wikipedia\n\n" + "\n\n".join(f"Row {i}: 12 EUR" for i in range(8)) + \
        "\n\nhttps://de.wikipedia.org/w/index.php?title=Apollo_11&printable=yes 5/10"
    text = clean_pdf(pages)
    assert "Wikipedia" not in text and "printable" not in text
    assert text.count("Section text") == 9
    assert "Row 3: 12 EUR" in text  # inside a page: content, even when it repeats with other numbers
    # One page, or a line on few pages: nothing is taken for a running line
    assert "Wikipedia" in clean_pdf(pages[:1])
    rare = [f"{word} begins here\n\nText\n\nend" for word in ("Alpha", "Beta", "Gamma", "Delta")]
    kept = clean_pdf(rare + ["Alpha begins here\n\nText\n\nend"])
    assert "Beta begins here" in kept and "end" not in kept.split()  # "end" closes every page: a footer


def test_bold_lines_become_headings_below_the_last_real_one():
    text = clean_pdf(["# **Apollo 11**\n\nIntro.\n\n**Rückflug**\n\nText.\n\n**0:08**\n\n**CC**\n\n"
                      "**Ein ganzer Satz in fett.**\n\n## Weblinks\n\n**Videos**\n\nx"])
    assert text.splitlines() == [
        "# Apollo 11", "", "Intro.", "", "## Rückflug", "", "Text.", "", "**0:08**", "", "**CC**", "",
        "**Ein ganzer Satz in fett.**", "", "## Weblinks", "", "### Videos", "", "x",
    ]
    assert clean("**Rückflug**\n\nText.") == "**Rückflug**\n\nText."  # PDFs only
