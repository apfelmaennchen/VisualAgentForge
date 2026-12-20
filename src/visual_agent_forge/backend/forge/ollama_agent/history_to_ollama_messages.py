from typing import Any

def history_to_ollama_messages(messages: list[dict[str, Any]], include_thinking: bool = True) -> list[dict[str, Any]]:
    """
    Converts session message objects with nested 'steps' arrays or flat
    Ollama message dicts into standard Ollama chat messages, as the model
    saw them during the turn: the tool calls of one round (steps with the
    same `round`) in one assistant message, their results after it. A
    history that differs from what the model saw makes Ollama read the
    whole turn again instead of taking it from its cache.

    include_thinking=False (the agent's include_thinking_history: false,
    e.g. gemma4): earlier turns' thinking is left out.
    """
    ollama_messages: list[dict[str, Any]] = []
    # The assistant message holding the current round's calls
    round_message: dict[str, Any] | None = None
    current_round: Any = None

    for item in messages:
        steps = item.get("steps")
        # Rounds are counted per turn: a new message starts afresh
        round_message, current_round = None, None

        # 1. UI Message Object with nested 'steps' array
        if steps and isinstance(steps, list) and len(steps) > 0:
            for step in steps:
                step_type = step.get("type")

                # 1a. Thinking Step
                if step_type == "thinking" and not include_thinking:
                    continue
                if step_type == "thinking":
                    thinking_text = step.get("content", "")
                    if ollama_messages and ollama_messages[-1].get("role") == "assistant":
                        last_msg = ollama_messages[-1]
                        existing = last_msg.get("thinking", "")
                        last_msg["thinking"] = f"{existing}\n{thinking_text}".strip() if existing else thinking_text
                    else:
                        ollama_messages.append({
                            "role": "assistant",
                            "content": "",
                            "thinking": thinking_text
                        })

                # 1b. Tool Execution Step (Expands to assistant call + tool result)
                elif step_type == "tool":
                    tool_name = step.get("name", "unknown_tool")
                    tool_args = step.get("args", {})
                    tool_result = step.get("result", "")

                    call = {"function": {"name": tool_name, "arguments": tool_args}}
                    step_round = step.get("round")
                    if round_message is not None and step_round is not None and step_round == current_round:
                        # Another call of the same round: same assistant message
                        round_message["tool_calls"].append(call)
                        ollama_messages.append({"role": "tool", "tool_name": tool_name, "content": str(tool_result)})
                        continue

                    # Attach function call request to preceding assistant message
                    if ollama_messages and ollama_messages[-1].get("role") == "assistant":
                        last_msg = ollama_messages[-1]
                        last_msg["tool_calls"] = [*last_msg.get("tool_calls", []), call]
                    else:
                        ollama_messages.append({"role": "assistant", "content": "", "tool_calls": [call]})

                    round_message = next(m for m in reversed(ollama_messages) if m.get("role") == "assistant")
                    current_round = step_round

                    # Append tool execution result
                    ollama_messages.append({
                        "role": "tool",
                        "tool_name": tool_name,
                        "content": str(tool_result),
                    })

                # 1c. Final Content/Text Step
                elif step_type in ("content", "text"):
                    content_text = step.get("content", "")
                    if ollama_messages and ollama_messages[-1].get("role") == "assistant":
                        last_msg = ollama_messages[-1]
                        existing = last_msg.get("content", "")
                        last_msg["content"] = f"{existing}\n{content_text}".strip() if existing else content_text
                    else:
                        ollama_messages.append({
                            "role": "assistant",
                            "content": content_text
                        })

            continue  # Nested steps successfully processed for this message

        # 2. Flat Message Object (e.g., standard User message or flat Ollama dict)
        role = item.get("role")
        if role:
            msg: dict[str, Any] = {
                "role": role,
                "content": item.get("content", "")
            }
            if "thinking" in item and include_thinking:
                msg["thinking"] = item["thinking"]
            if "tool_calls" in item:
                msg["tool_calls"] = item["tool_calls"]
            if "tool_name" in item:
                # Ollama's field for the tool a result belongs to
                msg["tool_name"] = item["tool_name"]
            if item.get("images"):
                # Images for vision models (file paths or base64), e.g. from
                # run_sub_agent; the ollama library loads the files
                msg["images"] = list(item["images"])

            ollama_messages.append(msg)

    return ollama_messages