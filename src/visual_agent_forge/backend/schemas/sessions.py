from typing import List
from pydantic import BaseModel

class SessionListResponse(BaseModel):
    sessions: List[str]
    count: int