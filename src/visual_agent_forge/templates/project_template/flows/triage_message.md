---
name: Triage a message
description: Sorts a customer message with a decision step (no text is generated) - which team, how urgent, how upset. Sure answers are routed at once, unsure ones come to you.
session_history: false
inputs:
  - name: message
    type: textarea
    label: The message
    default: "Hello, I was charged twice for my order 4711 and need the money back before Friday. This is really annoying!"
  - name: threshold
    type: number
    label: Route on its own above this confidence (0-1)
    default: 0.75
output: result
steps:
  # 1. A decision: three questions about the message in one fast call, each
  #    answered with probabilities (Ollama v0.35+, a System One model such
  #    as nimble; VAF_DECISION_MODEL)
  - id: triage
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

  # 2. Sure enough: routed without anyone. Not sure: you choose, with the
  #    model's probabilities in front of you and its guess pre-selected
  - id: route
    type: condition
    condition: steps.triage.team.confidence >= inputs.threshold
    then:
      - id: routed
        type: script
        script: routed
        execution_mode: python
        inputs:
          triage: "{{ steps.triage }}"
    else:
      - id: review
        type: hitl
        message: "Not sure which team should handle this message (confidence {{ steps.triage.team.confidence }}). Please choose."
        show: "{{ steps.triage.team.probabilities }}"
        form:
          - name: team
            type: choice
            options: [billing, support, sales, other]
            default: "{{ steps.triage.team.choice }}"

  # 3. One line on what happened; the condition's result is the branch's
  - id: result
    type: script
    script: result
    execution_mode: python
    inputs:
      triage: "{{ steps.triage }}"
      route: "{{ steps.route }}"
---

### Triage a message

What a flow can do with a decision and a chat cannot: act on an answer
*and on how sure it is*.

| Step | Shows |
|---|---|
| `triage` | a **decision step**: three questions (`choice`, `yes_no`, `score`) in one call, answered with probabilities, no text generated |
| `route` | a condition on the answer's **confidence**: above the threshold the flow goes on alone |
| `routed` | inline Python: where the message goes (here only reported; in a real flow a tool step: move the mail, create a ticket) |
| `review` | the unsure ones come to you: the probabilities shown, the model's guess pre-selected |
| `result` | inline Python: one line on what happened |

Needs Ollama v0.35 or later and a System One model (`ollama pull nimble`;
another one with `VAF_DECISION_MODEL` or `model:` on the step). Try a clear
message and a vague one ("Something is wrong with my account") and watch
the confidence. Confidence says how concentrated the probabilities are,
not whether the answer is right: try a decision on real messages before it
acts alone, and tune the threshold.

To sort every new mail: give the flow an input `body` instead of
`message` and a mail trigger (`triggers: [{mail: INBOX}]`), then route with
`imap_move_email` instead of reporting.

```python
def routed(triage):
    team = triage["team"]
    return {"team": team["choice"], "by": f"the model ({team['confidence']:.0%} sure)"}


def result(triage, route):
    team = route.get("team") if isinstance(route, dict) else None
    by = route.get("by", "you") if isinstance(route, dict) else "you"
    urgent = triage["urgent"]
    # 59 % yes is no answer: below this confidence the urgency is unclear
    if urgent["confidence"] < 0.3:
        urgent = "urgency unclear"
    else:
        urgent = "urgent" if urgent["yes"] else "not urgent"
    mood = triage["mood"]["level"]
    return f"To {team} ({urgent}, the customer seems {mood}); decided by {by}."
```
