"""vaf bench-flow without a model: the bench's meeting flow runs with a
stand-in for the agents, its review is answered unchanged, the task list
is counted against the transcript's key; and the keys catch the ways a
model words the tasks of the long meeting."""

import asyncio

import pytest

from visual_agent_forge.backend.services import flow_bench, meeting_score, model_bench
from visual_agent_forge.backend.services.flows.flow_executor_service import FlowExecutorService
from visual_agent_forge.backend.services.flows.step_handlers import BaseStepHandler
from visual_agent_forge.schemas.flows import StepType


def task(who, what, until=""):
    return {"who": who, "what": what, "until": until}


STRATEGY = [
    task("Michael", "SSL-Zertifikate erneuern und Firewall-Regeln anpassen", "heute, 10 Uhr"),
    task("Michael", "Server-Migration der Produktivumgebung durchführen", "kommenden Dienstag"),
    task("Michael", "Produktfotos in der Lagerhalle machen und in den Freigabe-Ordner legen", "Mittwoch, 14 Uhr"),
    task("Sarah", "Entwurf der flexiblen Rabattmatrix", "Montagvormittag"),
    task("Sarah", "Landingpage-Texte auf Tonalität gegenlesen", "Mittwochfrüh"),
    task("David", "AVV-Vorlagen prüfen und Zusatz zum Speicherort einbauen", "Freitagmittag"),
    task("Lisa", "Finale Freigabe der Landingpage", "Ende der Woche"),
]

# The long meeting as a careful model writes it: other words than the key,
# the corrected date, the hand-over, everyone, nobody
LONG = [
    task("Anna", "Angebot für die zweite Phase (Online-Vorbestellung) an Bäckerei Krume schicken", "nächsten Freitag"),
    task("Anna", "Bei Frau Krume den Zugang zum Kassensystem anfragen", "morgen früh"),
    task("Anna", "Erstgespräch mit der Gärtnerei Grün vor Ort vereinbaren", "Ende der Woche"),
    task("Anna", "Angebot für einen Wartungsvertrag an Studio Licht", "Ende November"),
    task("Anna", "Aktuelle Referenzliste für die Messe zusammenstellen", "bis zur Messe"),
    task("Anna", "Texte für den Messe-Flyer schreiben", "nach dem Krume-Angebot"),
    task("Ben", "Schnittstelle des Kassensystems prüfen"),
    task("Ben", "Schätzung für die Bestellfunktion an Anna geben", "Dienstag"),
    task("Ben", "Staging-Umgebung für die Vorbestellung einrichten", "Mittwoch"),
    task("Ben", "Backup-Test auf dem neuen Server", "27. November"),
    task("Ben", "Termin für den Serverumzug vorschlagen", "nach dem Backup-Test"),
    task("Ben", "Emils Schätzung für den Grün-Shop gegenlesen", "Montag"),
    task("Ben", "Sicherheitsupdates auf den sechs Kundenseiten einspielen", "diese Woche, Freitagabend"),
    task("Ben", "Emil Schreibrechte im Ticketsystem geben", "direkt nach der Runde"),
    task("David", "Messestand (größer) buchen", "Ende des Monats"),
    task("David", "Genaue Kosten des größeren Stands an Clara schicken"),
    task("David", "Flyer-Entwurf mit Platzhaltern erstellen"),
    task("David", "Social-Media-Post zur Vorbestellung", "sobald live"),
    task("David", "Blogartikel über das Projekt Krume schreiben", "Mitte Dezember"),
    task("Clara", "Budget mit der Geschäftsführung klären", "15. November"),
    task("Clara", "Mail an die drei Kunden mit eigener Domain", "sobald der Umzugstermin steht"),
    task("Clara", "Vertragsentwurf für Grün vom Anwalt prüfen lassen", "nach dem Erstgespräch"),
    task("Emil", "Schätzung für den Webshop der Gärtnerei Grün", "Dienstag"),
    task("Emil", "Alte Tickets durchgehen und schließen", "Ende des Monats"),
    task("Emil", "Weihnachtsfeier organisieren"),
    task("alle", "Urlaub für Dezember und Januar in den Teamkalender eintragen", "Freitag"),
    task("", "Datenschutzerklärung der eigenen Seite prüfen"),
    task("", "Bewirtung am Messestand klären"),
    task("", "Barrierefreiheit der eigenen Seite prüfen lassen"),
]


def test_the_long_meeting_in_other_words_is_counted_right():
    result = meeting_score.score(meeting_score.transcripts()["besprechung_lang"], LONG)
    assert result.missed == [] and result.unmatched == [] and result.duplicates == []
    assert (result.found, result.right_person, result.total) == (29, 29, 29)
    assert result.wrong_person == [] and result.wrong_date == [] and result.no_tasks == []
    assert all(ok for _, ok in result.traps) and len(result.traps) == 11


def test_the_mistakes_a_model_makes_are_named():
    tasks = [*LONG]
    tasks[9] = task("Ben", "Backup-Test", "20. November")  # the date before the correction
    tasks[22] = task("Ben", "Schätzung für den Grün-Shop", "Dienstag")  # not handed over
    tasks[24] = task("", "Weihnachtsfeier organisieren")  # open, though Emil took it
    tasks += [task("Anna", "Das Angebot für Krume rausschicken", "Freitag"),  # said again
              task("Ben", "SSL-Zertifikat erneuern"),  # done
              task("Clara", "Zeiterfassung vereinheitlichen")]  # next meeting
    del tasks[17]  # the social media post
    result = meeting_score.score(meeting_score.transcripts()["besprechung_lang"], tasks)

    assert result.missed == ["the social media post"]
    assert result.wrong_person == ["estimate for Grün's shop: Ben (should be Emil)",
                                   "the Christmas party: offen (should be Emil)"]
    assert result.wrong_date == ["backup test: '20. November' (27)"]
    assert len(result.duplicates) == 1 and "Krume" in result.duplicates[0]
    assert len(result.no_tasks) == 2 and result.unmatched == []
    missed = [what for what, ok in result.traps if not ok]
    assert len(missed) == 4 and any("corrected date" in m for m in missed)


def test_a_line_no_key_knows_is_left_for_a_person():
    result = meeting_score.score(meeting_score.transcripts()["strategie_meeting"],
                                 [*STRATEGY, task("Thomas", "Moderation des nächsten Meetings")])
    assert result.found == 7 and result.unmatched == ["Thomas | Moderation des nächsten Meetings"]


def test_unknown_transcripts_are_named():
    assert meeting_score.names("crm_meeting.txt") == ["crm_meeting"]
    with pytest.raises(ValueError, match="Transcripts: besprechung, besprechung_lang"):
        meeting_score.names("poems")


class Agents(BaseStepHandler):
    """The extractor answers with the strategy meeting's tasks, the mailer
    with a draft; a mail to Lisa fails."""

    def __init__(self) -> None:
        self.calls = []

    async def execute(self, step, step_index, context, resolved_inputs):
        self.calls.append((step.agent_id, resolved_inputs.get("who")))
        if step.task_id == "extract_meeting_tasks":
            assert "Rabattmatrix" in resolved_inputs["transcript"]
            return {"tasks": STRATEGY}
        if resolved_inputs["who"] == "Lisa":
            raise RuntimeError("the model stopped")
        return {"subject": "Deine Aufgaben", "body": f"Hallo {resolved_inputs['who']},\n{resolved_inputs['tasks']}"}


@pytest.fixture
def no_ollama(monkeypatch):
    monkeypatch.setattr(model_bench, "ollama_version", lambda client: "test")
    monkeypatch.setattr(model_bench, "unload", lambda client, model: None)


def test_the_flow_runs_through_its_review_and_is_counted(tmp_path, no_ollama):
    executor, agents = FlowExecutorService(), Agents()
    executor.register_custom_handler(StepType.AGENT, agents)
    out = tmp_path / "out"
    bench = asyncio.run(flow_bench.run(["m:1", "m:2"], tmp_path / "work", out, ["strategie_meeting"],
                                       options={"think": "low"}, executor=executor))

    assert [(r.model, r.run) for r in bench.results] == [("m:1", 1), ("m:2", 1)]
    result = bench.results[0]
    assert result.status == "completed", result.error
    # The review was answered with the list unchanged: a mail per person, Lisa's failed
    assert (result.people, result.drafted) == (4, 3)
    assert ("meeting_mailer", "Michael") in agents.calls
    assert result.score.found == 7 and result.score.right_person == 7
    assert (out / result.record_file).read_text().startswith("# Run record: Tasks from a meeting (bench)")

    report = flow_bench.markdown(bench)
    assert "| m:1 | strategie_meeting | 1 | completed |" in report and "| 7 of 7 | 7 | 7 of 7 | 4 of 4 | 0 |" in report
    assert "3 of 4 in" in report and "options: think low" in report
    # What the agents ran with; the mailer keeps think: false whatever is given
    assert "meeting_extractor num_ctx 32768, think low" in report
    assert "meeting_mailer num_ctx 8192, think False" in report
    assert flow_bench.save(bench, out).is_file() and (out / "report.json").is_file()


def test_every_agent_of_the_flow_runs_on_the_model(tmp_path):
    project = model_bench.make_project(tmp_path)
    flow_bench.install_flow(project)
    used = flow_bench.set_model(project, "qwen4", {"draft_num_predict": 2})
    assert "think" not in used["meeting_extractor"] and used["meeting_mailer"]["think"] is False
    assert "think: the model's default" in flow_bench._options_line(used["meeting_extractor"])
    for agent in flow_bench.AGENTS:
        text = (tmp_path / "bench" / "agents" / f"{agent}.md").read_text(encoding="utf-8")
        assert "model: qwen4" in text and "draft_num_predict: 2" in text and "num_ctx:" in text


def test_the_command_takes_models_transcripts_and_runs():
    from visual_agent_forge.cli import build_parser

    args = build_parser().parse_args(["bench-flow", "gemma4:26b", "qwen4", "--transcript", "crm_meeting",
                                      "--runs", "2", "--option", "think=low"])
    assert args.models == ["gemma4:26b", "qwen4"] and args.transcript == "crm_meeting"
    assert args.runs == 2 and args.option == [("think", "low")]


CRM = [
    task("Michael", "Technischen Umsetzungsplan für den CRM-Webhook schreiben, HubSpot-API-Limits prüfen", "Mittwoch"),
    task("Michael", "Pflichtfelder im CRM mit Sarah abstimmen", "heute Nachmittag"),
    task("Michael", "Externe Freelancer per Mail kontaktieren, Frist bis zum 15.", "heute"),
    task("Michael", "Schritte im internen Wiki dokumentieren", "Freitag"),
    task("Sarah", "Pflichtfelder tabellarisch zusammentragen"),
    task("Sarah", "Vektorgrafiken über Werkstudentin Anna erstellen lassen, falls die Agentur nicht liefert",
         "morgen früh"),
    task("Lisa", "Mit der Agentur telefonieren", "direkt nach dem Meeting"),
    task("Lisa", "Rohdaten an Sarah weiterleiten", "sofort"),
    task("Lisa", "Schichtplan für den Standdienst an alle schicken", "heute Abend"),
    task("alle", "Antworten und Änderungswünsche zum Schichtplan in den Kalender eintragen", "Freitag"),
]
SHORT = [
    task("Anna", "Angebot an Bäckerei Krume schicken", "nächsten Freitag"),
    task("Anna", "Zugang zum Kassensystem bei Frau Krume anfragen", "heute"),
    task("Anna", "Referenzliste zusammenstellen", "bis zur Messe"),
    task("Anna", "Flyer-Texte schreiben", "nach dem Krume-Angebot"),
    task("Ben", "Schnittstelle im Kassensystem prüfen"),
    task("Ben", "Schätzung für die Bestellfunktion", "Donnerstag"),
    task("Ben", "Staging-Umgebung einrichten", "Mittwoch"),
    task("Ben", "Backup auf dem neuen Server testen", "20. November"),
    task("Ben", "Umzugstermin vorschlagen", "nach dem Backup-Test"),
    task("David", "Messestand buchen", "Ende des Monats"),
    task("David", "Flyer-Entwurf mit Platzhaltern"),
    task("Clara", "Budget mit der Geschäftsführung klären", "15. November"),
    task("Clara", "Mail an die drei Kunden zum Umzug", "sobald der Termin steht"),
    task("", "Datenschutzerklärung prüfen"),
    task("", "Bewirtung am Messestand"),
]


@pytest.mark.parametrize("name, tasks", [("crm_meeting", CRM), ("besprechung", SHORT),
                                         ("strategie_meeting", STRATEGY)])
def test_every_key_takes_a_right_list(name, tasks):
    result = meeting_score.score(meeting_score.transcripts()[name], tasks)
    assert result.found == result.right_person == result.total == len(tasks)
    assert result.unmatched == result.wrong_date == result.duplicates == []
    assert all(ok for _, ok in result.traps)


def test_what_models_really_wrote_is_counted_right():
    """Lines of the first real runs (2026-12-07) the count got wrong."""
    long_key = meeting_score.transcripts()["besprechung_lang"]
    # A merged line stands for both of its person's tasks
    merged = meeting_score.score(long_key, [task("Ben", "Schnittstelle der Kasse prüfen und Schätzung für Krume abgeben",
                                                 "Dienstag")])
    assert merged.found == 2 and merged.duplicates == []
    # What a model puts in brackets names other tasks: not counted
    booked = meeting_score.score(long_key, [task("David", "Messestand buchen (vorläufig, Storno bis Mitte Dezember "
                                                          "kostenlos)", "Ende des Monats")])
    assert booked.found == 1 and "the stand's cost to Clara" in booked.missed
    # Two names for a task two people agree on; the agency called, not plan B
    crm = meeting_score.score(meeting_score.transcripts()["crm_meeting"], [
        task("Michael und Sarah", "Pflichtfelder im CRM abstimmen; Sarah trägt sie tabellarisch zusammen"),
        task("Lisa", "Mit der Agentur telefonieren, damit die Vektorgrafiken geliefert werden")])
    assert crm.found == 3 and crm.wrong_person == []
    # A follow-up a strict reading counts is no duplicate; the migration is not the SSL fix
    strategy = meeting_score.score(meeting_score.transcripts()["strategie_meeting"], [
        *STRATEGY[:1], task("Michael", "Info schicken, sobald der SSL-Fix durch ist", "heute"),
        task("Michael", "Produktiv-Migration direkt nach dem SSL-Fix durchführen", "kommenden Dienstag")])
    assert strategy.duplicates == [] and strategy.found == 2


def test_other_words_of_small_models_are_known():
    """gemma4:e4b's wordings (2026-12-07): the budget as the figures from
    the management, the photos as taking pictures of the devices."""
    short = meeting_score.score(meeting_score.transcripts()["besprechung"], [
        task("Clara", "Zahlen von der Geschäftsführung für das nächste Quartal klären", "15. November")])
    assert short.found == 1 and short.unmatched == []
    strategy = meeting_score.score(meeting_score.transcripts()["strategie_meeting"], [
        task("Michael", "Am Mittwoch in die Lagerhalle gehen und die neuen Geräte ablichten", "Mittwoch, 14 Uhr")])
    assert strategy.found == 1 and strategy.unmatched == []


def test_a_deadline_said_in_the_meeting_is_checked():
    """Every task whose deadline the meeting names has a check, not only
    the traps: a vague line without its date is found, its date is not."""
    result = meeting_score.score(meeting_score.transcripts()["crm_meeting"], [
        task("Lisa", "Mit der Agentur telefonieren"), task("Lisa", "Rohdaten an Sarah weiterleiten", "sofort")])
    assert result.found == 2 and (result.dated, result.dated_total) == (1, 2)
    assert result.wrong_date == ["call the agency: '' (gleich|sofort|anschluss|nach dem meeting|direkt)"]


def test_wordings_of_the_think_low_runs():
    """Lines of the runs with one thinking level (2026-12-08)."""
    long_key = meeting_score.transcripts()["besprechung_lang"]
    result = meeting_score.score(long_key, [
        task("Anna", "Angebot für Studio Licht machen", "bis Ende November"),
        task("Ben", "Emil Schreibrechte geben", "sofort"),
        task("Ben", "Sicherheitsupdates durchführen", "diese Woche"),
        task("Emil", "Bei Sicherheitsupdates zuschauen (Einarbeitung)", "nächstes Mal")])
    assert result.found == 3 and result.unmatched == result.duplicates == []
    crm = meeting_score.score(meeting_score.transcripts()["crm_meeting"], [
        task("Sarah", "Flyer-Druck im Notfall übernehmen (via Anna)", "falls die Agentur bis morgen früh nicht liefert")])
    assert crm.found == 1 and crm.unmatched == []


def test_wordings_of_the_runs_without_thinking():
    """Lines of the think=false runs (2026-12-08): time tracking listed as
    open is no task, a meeting with Sarah this afternoon is the agreement."""
    long_result = meeting_score.score(meeting_score.transcripts()["besprechung_lang"], [
        task("", "Einheitliches Vorgehen beim Erfassen/Beobachten von Stunden festlegen", "Nächste Runde")])
    assert long_result.no_tasks and long_result.unmatched == []
    crm = meeting_score.score(meeting_score.transcripts()["crm_meeting"], [
        task("Michael", "heute Nachmittag noch kurz mit Sarah zusammensetzen", "heute Nachmittag")])
    assert crm.found == 1 and crm.unmatched == []
