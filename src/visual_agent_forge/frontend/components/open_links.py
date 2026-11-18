"""
Visual Agent Forge - Open a Link VAF Could Not Load
===================================================
Under an error that names a web address (scrape_website could not load a
page, often a publisher's CAPTCHA or a login), a button opens it in the
person's own browser: there the CAPTCHA can be solved and the PDF saved,
which VAF's server cannot do. Saved, it goes into the knowledge base by
hand (Knowledge › Upload). No download by VAF: it would meet the same
wall.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import re

from nicegui import ui

URL = re.compile(r"https?://[^\s'\"<>()\[\]`]+")
MAX_LINKS = 5


def urls_in(text: object) -> list[str]:
    """The web addresses in an error text, in order, each once, without a
    trailing full stop or comma."""
    found = [u.rstrip(".,;:!?") for u in URL.findall(str(text or ""))]
    return list(dict.fromkeys(u for u in found if u))[:MAX_LINKS]


def render_open_links(text: object) -> None:
    """A button per address in an error text, if there is any."""
    links = urls_in(text)
    if not links:
        return
    with ui.column().classes("w-full gap-1"):
        for url in links:
            with ui.row().classes("w-full items-center gap-2 no-wrap"):
                ui.button("Open in browser", icon="open_in_new",
                          on_click=lambda u=url: ui.navigate.to(u, new_tab=True)).props(
                    "flat dense no-caps size=sm color=primary")
                ui.label(url).classes("text-xs text-slate-500 truncate min-w-0").tooltip(url)
        ui.label("VAF could not load it (often a CAPTCHA or a login). Your browser can: save the file "
                 "and add it under Knowledge › Upload.").classes("text-xs text-slate-500")
