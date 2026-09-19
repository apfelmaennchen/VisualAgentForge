import datetime
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool

@ollama_tool(
        name="get_current_datetime", 
        description=(
                    "Retrieves the precise current system date, time, year, and day of the week. "
                    "Use this tool FIRST whenever a user query requires real-time accuracy, "
                    "time-sensitive data, or before performing web searches on current, "
                    "latest or recent news, events or information."
                )
        )
def get_current_datetime() -> str:
        now = datetime.datetime.now()
        return now.strftime("Date: %Y-%m-%d, Day of the Week: %A")