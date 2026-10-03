---
name: Compare decision and agent
description: The same message sorted twice - by a decision step (probabilities, no text) and by an agent step (a model writing JSON) - side by side. Compare the answers here and the durations on the step cards.
session_history: false
inputs:
  - name: message
    type: textarea
    label: The message
    default: "Something is wrong with my booking! Really annoying!"
output: compare
steps:
  # 1. Decision step: three questions in one call, answered with
  #    probabilities (Ollama v0.35+, a System One model such as nimble)
  - id: decision
    type: decision
    state: "{{ inputs.message }}"
    questions:
      team:
        type: choice
        instructions: Which team should handle this message?
        criteria:
          billing: Payments, invoices, refunds
          support: Problems using the product
          sales: Offers, prices, new orders
          other: Anything else, including spam
      urgent:
        type: yes_no
        instructions: Does it need an answer today?
        criteria:
          yes: A deadline within days, a blocked customer, or money at stake
          no: It can wait for the normal queue
      mood:
        type: score
        instructions: How does the customer feel?
        criteria: [angry, annoyed, neutral, pleased]

  # 2. Agent step: the same questions to a lean agent (no tools, no
  #    thinking) that answers as JSON (task with an output schema)
  - id: agent
    type: agent
    agent_id: data_extractor
    task_id: classify_message
    inputs:
      message: "{{ inputs.message }}"

  # 3. Both answers side by side
  - id: compare
    type: script
    script: compare
    execution_mode: python
    inputs:
      decision: "{{ steps.decision }}"
      agent: "{{ steps.agent }}"
---

### Compare decision and agent

The same message, sorted by both kinds of step, so you can see the
difference on your own messages and your own computer.

| | Decision step | Agent step |
|---|---|---|
| How | the model scores the options | the model writes JSON |
| Answers | the choice **and how sure** (probabilities, confidence) | the choice, and a reason in words |
| Outside the options | impossible | possible (the schema catches most) |
| Speed | one short call, no text generated | generates every token of the JSON |
| Needs | Ollama v0.35+, a System One model | any chat model (`VAF_DEFAULT_MODEL`) |

After a run, the **result** shows both answers in one table; the
**durations** are on the step cards (`decision`, `agent`). The first run
includes loading the models; run it twice to compare. Try a clear message,
a vague one (the default), and German ones.

What to look for: where both agree, the decision step's answer came
faster and says how sure it is. Where they differ, the decision step's
confidence is usually low: a message a person should look at
(*Triage a message* routes exactly on that).

```python
def compare(decision, agent):
    team, urgent, mood = decision["team"], decision["urgent"], decision["mood"]
    rows = [
        ("Team", f"{team['choice']} ({team['probability']:.0%}, confidence {team['confidence']:.2f})",
         agent.get("team"), team["choice"] == agent.get("team")),
        ("Urgent", f"{'yes' if urgent['yes'] else 'no'} ({urgent['probability']:.0%}, confidence "
                   f"{urgent['confidence']:.2f})",
         "yes" if agent.get("urgent") else "no", urgent["yes"] == bool(agent.get("urgent"))),
        ("Mood", f"{mood['level']} (confidence {mood['confidence']:.2f})", agent.get("mood"),
         mood["level"] == agent.get("mood")),
    ]
    lines = ["| | Decision step | Agent step | Same |", "|---|---|---|---|"]
    lines += [f"| {name} | {left} | {right} | {'✓' if same else '✗'} |" for name, left, right, same in rows]
    lines += ["", f"The agent's reason: {agent.get('reason', '')}", "",
              "Durations: on the step cards `decision` and `agent` (the first run includes loading the models)."]
    return "\n".join(lines)
```
