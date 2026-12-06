"""
Visual Agent Forge - Counting a Meeting's Task List
===================================================
`vaf bench-flow` counts the tasks a model found in a bench transcript
against its key (bench_data/meeting_keys.yaml): found, with the right
person, the traps (a corrected date, a hand-over, tasks nobody took on),
duplicates, and what is no task. Patterns, not a judging model: a second
model would measure itself along. What no key matches is listed for a
person to read (a mistake, or a wording the patterns miss).

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any

import yaml

KEYS_FILE = Path(__file__).parent / "bench_data" / "meeting_keys.yaml"
# What a list writes for a task nobody took on, or for everyone
NOBODY = {"", "offen", "niemand", "nobody", "-", "–", "n/a", "unklar", "tbd", "keiner", "none", "open"}
EVERYONE = {"alle", "team", "everyone", "jeder", "all"}


@dataclass
class Key:
    who: str
    task: str
    match: list[str]
    not_: list[str] = field(default_factory=list)
    check: str | None = None
    trap: str | None = None

    def matches(self, text: str) -> bool:
        return all(re.search(p, text) for p in self.match) and not any(re.search(p, text) for p in self.not_)


@dataclass
class Transcript:
    name: str
    title: str
    tasks: list[Key]
    optional: list[Key]
    no_tasks: list[Key]

    @property
    def text(self) -> str:
        return (KEYS_FILE.parent / f"{self.name}.txt").read_text(encoding="utf-8")


@dataclass
class Score:
    total: int  # tasks in the key
    found: int = 0
    right_person: int = 0
    traps: list[tuple[str, bool]] = field(default_factory=list)  # (what it tests, passed)
    missed: list[str] = field(default_factory=list)
    wrong_person: list[str] = field(default_factory=list)  # "task: who (should be X)"
    wrong_date: list[str] = field(default_factory=list)
    duplicates: list[str] = field(default_factory=list)
    no_tasks: list[str] = field(default_factory=list)  # listed, but no task
    unmatched: list[str] = field(default_factory=list)  # for a person to read
    listed: int = 0


def _key(entry: dict[str, Any]) -> Key:
    return Key(who=str(entry.get("who") or ""), task=str(entry["task"]), match=list(entry["match"]),
               not_=list(entry.get("not") or []), check=entry.get("check"), trap=entry.get("trap"))


@cache
def transcripts() -> dict[str, Transcript]:
    data = yaml.safe_load(KEYS_FILE.read_text(encoding="utf-8"))
    return {name: Transcript(name=name, title=entry["title"], tasks=[_key(e) for e in entry["tasks"]],
                             optional=[_key(e) for e in entry.get("optional") or []],
                             no_tasks=[_key(e) for e in entry.get("no_tasks") or []])
            for name, entry in data.items()}


def names(value: str | None) -> list[str]:
    """The transcripts named (default: all); ValueError names the ones there are."""
    known = transcripts()
    wanted = [n.strip().removesuffix(".txt") for n in (value or "").split(",") if n.strip()] or list(known)
    unknown = [n for n in wanted if n not in known]
    if unknown:
        raise ValueError(f"No transcript {', '.join(unknown)}. Transcripts: {', '.join(known)}")
    return wanted


def same_person(who: str, key_who: str) -> bool:
    who = who.strip().lower()
    if key_who == "":
        return who in NOBODY
    if key_who == "alle":
        return who in EVERYONE
    return who.split()[0].strip(".,:") == key_who.lower() if who else False


def _what(task: dict[str, Any]) -> str:
    return str(task.get("what") or "").lower()


def _dated(task: dict[str, Any]) -> str:
    return f"{task.get('what') or ''} {task.get('until') or ''}".lower()


def _best(keys: list[Key], who: str, text: str) -> Key | None:
    """Of the keys that match, the one of the same person (a merged line
    "Clara: mail to the customers once the move date is set" also matches
    Ben's move date)."""
    matching = [k for k in keys if k.matches(text)]
    return next((k for k in matching if same_person(who, k.who)), matching[0] if matching else None)


def score(transcript: Transcript, tasks: list[dict[str, Any]]) -> Score:
    result = Score(total=len(transcript.tasks), listed=len(tasks))
    seen: dict[str, bool] = {}  # key task -> found with the right person
    passed: dict[str, bool] = {}
    for task in tasks:
        if not isinstance(task, dict):
            result.unmatched.append(str(task))
            continue
        # Matched by the task alone: a deadline often names another task
        # ("Flyer texts | after the Krume offer"); the check reads both
        who, text = str(task.get("who") or ""), _what(task)
        line = f"{who or 'offen'} | {task.get('what') or ''}" + (f" | {task['until']}" if task.get("until") else "")
        key = _best(transcript.tasks, who, text)
        if key is None:
            if _best(transcript.optional, who, text) is not None:
                continue
            nothing = _best(transcript.no_tasks, who, text)
            (result.no_tasks if nothing else result.unmatched).append(line)
            continue
        right_person = same_person(who, key.who)
        dated = key.check is None or bool(re.search(key.check, _dated(task)))
        if key.task in seen:
            # Listed twice: counts as a mistake; the right person or date
            # in one of the two is still the task found right
            result.duplicates.append(line)
            if right_person and not seen[key.task]:
                seen[key.task] = True
                result.right_person += 1
            passed[key.task] = passed[key.task] or (right_person and dated)
            continue
        seen[key.task] = right_person
        result.found += 1
        if right_person:
            result.right_person += 1
        else:
            result.wrong_person.append(f"{key.task}: {who or 'offen'} (should be {key.who or 'nobody'})")
        if not dated:
            result.wrong_date.append(f"{key.task}: '{task.get('until') or ''}' ({key.check})")
        passed[key.task] = right_person and dated
    for key in transcript.tasks:
        if key.task not in seen:
            result.missed.append(key.task)
        if key.trap:
            result.traps.append((f"{key.task}: {key.trap}", passed.get(key.task, False)))
    return result
