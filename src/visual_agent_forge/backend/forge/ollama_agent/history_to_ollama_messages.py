from typing import Any

def history_to_ollama_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Converts session message objects with nested 'steps' arrays or flat
    Ollama message dicts into standard Ollama chat messages.
    """
    ollama_messages: list[dict[str, Any]] = []

    for item in messages:
        steps = item.get("steps")

        # 1. UI Message Object with nested 'steps' array
        if steps and isinstance(steps, list) and len(steps) > 0:
            for step in steps:
                step_type = step.get("type")

                # 1a. Thinking Step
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

                    # Attach function call request to preceding assistant message
                    if ollama_messages and ollama_messages[-1].get("role") == "assistant":
                        last_msg = ollama_messages[-1]
                        tool_calls = last_msg.get("tool_calls", [])
                        tool_calls.append({
                            "function": {
                                "name": tool_name,
                                "arguments": tool_args,
                            }
                        })
                        last_msg["tool_calls"] = tool_calls
                    else:
                        ollama_messages.append({
                            "role": "assistant",
                            "content": "",
                            "tool_calls": [{
                                "function": {
                                    "name": tool_name,
                                    "arguments": tool_args,
                                }
                            }]
                        })

                    # Append tool execution result
                    ollama_messages.append({
                        "role": "tool",
                        "name": tool_name,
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
            if "thinking" in item:
                msg["thinking"] = item["thinking"]
            if "tool_calls" in item:
                msg["tool_calls"] = item["tool_calls"]
            if "name" in item:
                msg["name"] = item["name"]
            if item.get("images"):
                # Images for vision models (file paths or base64), e.g. from
                # run_sub_agent; the ollama library loads the files
                msg["images"] = list(item["images"])

            ollama_messages.append(msg)

    return ollama_messages