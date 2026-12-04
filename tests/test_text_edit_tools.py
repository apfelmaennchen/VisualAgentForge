"""apply_text_edits and compare_texts: changes built in word for word,
tolerant of the line breaks and quotation marks a PDF and a model bring,
and nothing guessed."""

from visual_agent_forge.backend.forge.tools.library.text_edit_tool import apply_text_edits, compare_texts, split_text

TEXT = ('Frau Beispiel arbeitete „stets sorgfältig“ und\nzuverlässig. '
        "Ihr Verhalten war einwandfrei.\n\nHamburg, 30. September 2026")


def test_edits_match_across_line_breaks_and_quotation_marks():
    result = apply_text_edits(text=TEXT, edits=[
        {"old": 'Frau Beispiel arbeitete "stets sorgfältig" und zuverlässig.', "new": "Frau Beispiel arbeitete sorgfältig."},
        {"old": "Diesen Satz gibt es nicht.", "new": "Neu."},
    ], insertions=[
        {"after": "Ihr Verhalten war einwandfrei.", "text": "Wir danken ihr."},
        {"after": "", "text": "Anlage: Zeugnis"},
        {"after": "Fehlt auch.", "text": "x"},
    ], _json_output=True)
    assert result["text"] == ("Frau Beispiel arbeitete sorgfältig. Ihr Verhalten war einwandfrei. Wir danken ihr."
                              "\n\nHamburg, 30. September 2026\n\nAnlage: Zeugnis")
    assert result["applied"] == 3
    assert result["not_found"] == [
        {"kind": "edit", "find": "Diesen Satz gibt es nicht.", "new": "Neu."},
        {"kind": "insertion", "find": "Fehlt auch.", "new": "x"}]
    # For a model: a summary, then the text
    text = apply_text_edits(text=TEXT, edits=[{"old": "einwandfrei", "new": "tadellos"}])
    assert text.startswith("Applied 1 change(s).") and "war tadellos." in text


def test_a_comma_more_or_less_between_words_still_matches():
    """A model copying a sentence adds or drops a comma; the words decide."""
    text = "Sein Verhalten gegenüber Kolleg:innen und Klient:innen sowie Partnern ist stets hervorragend. Ende."
    result = apply_text_edits(text=text, edits=[
        {"old": "gegenüber Kolleg:innen und Klient:innen, sowie Partnern ist stets hervorragend.",
         "new": "gegenüber Kolleg:innen, Klient:innen und Partnern ist stets einwandfrei."}], _json_output=True)
    assert result["text"] == ("Sein Verhalten gegenüber Kolleg:innen, Klient:innen und Partnern ist stets einwandfrei. "
                              "Ende.")
    # Other words are still not found
    missing = apply_text_edits(text=text, edits=[{"old": "Klient:innen sowie Kunden", "new": "x"}], _json_output=True)
    assert missing["applied"] == 0 and missing["not_found"]


def test_an_insertion_after_an_edited_sentence_follows_the_edit():
    text = "Er arbeitete stets äußerst sorgfältig. Er war beliebt."
    result = apply_text_edits(
        text=text, edits=[{"old": "Er arbeitete stets äußerst sorgfältig.", "new": "Er arbeitete stets sorgfältig."}],
        insertions=[{"after": "Er arbeitete stets äußerst sorgfältig.", "text": "Er war verschwiegen."}],
        _json_output=True)
    assert result["text"] == "Er arbeitete stets sorgfältig. Er war verschwiegen. Er war beliebt."
    assert result["applied"] == 2 and not result["not_found"]


def test_regex_characters_in_passages_are_literal():
    result = apply_text_edits(text="Preis (netto): 5 €. Rest.", edits=[{"old": "(netto): 5 €.", "new": "(brutto): 6 €."}],
                              _json_output=True)
    assert result["text"] == "Preis (brutto): 6 €. Rest." and not result["not_found"]


def test_compare_lists_changed_sentences_words_and_missing_passages():
    before = "Sie arbeitete stets sorgfältig. Ihr Verhalten war einwandfrei. Sie war pünktlich."
    after = ("Hier ist der überarbeitete Text:\n```\n"
             "Sie arbeitete stets sorgfältig. Ihr Verhalten war tadellos.\n```")
    result = compare_texts(before=before, after=after, keep=["stets sorgfältig", "war einwandfrei", "nie im Text"],
                           max_words=6, _json_output=True)
    assert result["text"] == "Sie arbeitete stets sorgfältig. Ihr Verhalten war tadellos."  # lead-in and fences gone
    assert result["changed"] == [{"before": "Ihr Verhalten war einwandfrei. Sie war pünktlich.",
                                  "after": "Ihr Verhalten war tadellos."}]
    # Only what was in 'before' can go missing
    assert result["missing"] == ["war einwandfrei"]
    assert (result["words_before"], result["words_after"], result["over_limit"]) == (11, 8, True)
    summary = compare_texts(before=before, after=before)
    assert summary.startswith("Words: 11 -> 11") and "Changed sentences: 0" in summary


def test_missing_passages_tell_a_tense_from_a_changed_grade():
    """An Endzeugnis changes the tense; that must not look like a changed
    grade, while 'vollsten' -> 'vollen' or a dropped 'stets' must."""
    before = ("Sie erledigt ihre Aufgaben stets zu unserer vollsten Zufriedenheit. "
              "Sie hat stets Initiative gezeigt. Ihr Verhalten war stets vorbildlich.")
    after = ("Sie erledigte ihre Aufgaben stets zu unserer vollen Zufriedenheit. "
             "Sie hatte stets Initiative gezeigt. Ihr Verhalten war vorbildlich.")
    keep = ["erledigt ihre Aufgaben stets", "stets zu unserer vollsten Zufriedenheit",
            "Sie hat stets Initiative", "war stets vorbildlich"]
    details = compare_texts(before=before, after=after, keep=keep, _json_output=True)["missing_details"]
    assert {d["passage"]: d["only_endings"] for d in details} == {
        "erledigt ihre Aufgaben stets": True, "Sie hat stets Initiative": True,
        "stets zu unserer vollsten Zufriedenheit": False, "war stets vorbildlich": False}
    closest = {d["passage"]: d["closest"] for d in details}
    assert closest["stets zu unserer vollsten Zufriedenheit"] == "stets zu unserer vollen Zufriedenheit."
    assert all(0 < d["similarity"] <= 1 for d in details)


def test_sentences_do_not_end_at_a_date_or_an_abbreviation():
    """A sentence per grade: '1. April' or 'z. B.' must not cut one in two,
    or the check grades half a sentence."""
    text = ("Frau Anna Beispiel war vom 1. April 2019 bis 30. September 2026 bei uns tätig. "
            "Sie hat z. B. den Einkauf bzw. das Lager geleitet. Er arbeitet seit 2019. Dr. Meier lobt sie!\n\n"
            "Hamburg, 30. September 2026")
    parts = [p["text"] for p in split_text(text=text, by="sentence", _json_output=True)["parts"]]
    assert parts == ["Frau Anna Beispiel war vom 1. April 2019 bis 30. September 2026 bei uns tätig.",
                     "Sie hat z. B. den Einkauf bzw. das Lager geleitet.", "Er arbeitet seit 2019.",
                     "Dr. Meier lobt sie!", "Hamburg, 30. September 2026"]


def test_an_edit_with_a_key_it_does_not_know_changes_nothing():
    """qwen4 wrote 'new_text' for 'new' (2026-12-04): the missing 'new' was
    read as empty, the passage deleted and "1 change(s)" reported, four
    times. Now an unknown key, a missing 'new' or a missing 'text' is an
    error, and no edit of the call is applied."""
    import pytest

    with pytest.raises(ValueError) as err:
        apply_text_edits(text=TEXT, edits=[
            {"old": "einwandfrei", "new": "tadellos"},
            {"old": "Ihr Verhalten", "new_text": "Ihr Auftreten"},
        ])
    message = str(err.value)
    assert message.startswith("Edit 2 has no text for 'new' (it has 'new_text', which edits do not know): "
                              "write it as {'old': 'passage of the text', 'new': 'its replacement'}")
    assert message.endswith("Nothing was changed.")
    for edits, insertions, expected in [
        ([{"old": "einwandfrei"}], None, "Edit 1 has no text for 'new'"),
        ([{"new": "x"}], None, "Edit 1 has no 'old' passage"),
        (None, [{"after": "", "content": "x"}], "Insertion 1 has no text for 'text' (it has 'content'"),
        (None, [{"after": ""}], "Insertion 1 has no text for 'text'"),
    ]:
        with pytest.raises(ValueError, match=expected.replace("(", r"\(").replace(")", r"\)")):
            apply_text_edits(text=TEXT, edits=edits, insertions=insertions)
    # Other keys beside 'new' come along from a model's suggestions
    assert apply_text_edits(text=TEXT, edits=[{"old": "einwandfrei", "new": "tadellos", "reason": "milder"}],
                            _json_output=True)["applied"] == 1
    # Deleting is said so: an empty 'new'
    assert "war ." in apply_text_edits(text=TEXT, edits=[{"old": "einwandfrei", "new": ""}], _json_output=True)["text"]
