"""Data in a review step, readable without a formatting script."""

from visual_agent_forge.frontend.components.flow_ui.readable import readable


def test_short_records_are_a_table():
    text = readable([{"email_id": "11", "sender": "Shop", "tags": ["a", "b"]}, {"email_id": "12", "sender": "Blog | News"}])
    assert text.splitlines() == [
        "| Email id | Sender | Tags |", "|---|---|---|",
        "| 11 | Shop | a, b |", "| 12 | Blog \\| News |  |",
    ]


def test_long_texts_and_nested_records():
    drafts = [{"recipient": "Frau Schulz", "body": "Dear ...\n\nSecond paragraph " + "x" * 90}, {"error": "no JSON"}]
    text = readable(drafts)
    assert text.startswith("**1.** **Recipient:** Frau Schulz") and "**Body:**\n\nDear" in text
    assert "**2.** **Error:** no JSON" in text
    suggestion = {"moves": [{"target_folder": "News", "reason": "newsletters",
                             "emails": [{"email_id": "11", "subject": "Sale"}]}], "keep": []}
    text = readable(suggestion)
    assert "**Target folder:** News" in text and "| Email id | Subject |" in text and "| 11 | Sale |" in text
    assert readable({"a": None, "b": True}) == "**A:** \n\n**B:** yes"
