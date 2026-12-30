from typing import Literal
from pydantic import BaseModel, Field, field_validator
from app.agents.demo import DEMO_TASK, DEFAULT_PROFILE

class CandidateProfile(BaseModel):
    name: str=Field(min_length=1,max_length=120)
    graduation_year: int=Field(ge=2020,le=2040)
    skills: list[str]=Field(min_length=1,max_length=60)
    projects: list[str]=Field(default_factory=list,max_length=15)
    locations: list[str]=Field(min_length=1,max_length=30)
    @field_validator("skills","projects","locations")
    @classmethod
    def bounded_strings(cls, items):
        if any(not s.strip() or len(s)>1000 for s in items):
            raise ValueError("Profile strings must be nonempty and at most 1000 characters")
        return [s.strip() for s in items]

class WorkflowCreate(BaseModel):
    task: str=Field(default=DEMO_TASK,min_length=1,max_length=2000)
    profile: CandidateProfile=Field(default_factory=lambda: CandidateProfile(**DEFAULT_PROFILE))
    mode: Literal["demo","live"]="demo"
    consent_to_llm: bool=False
    crash_on_resume: bool=False
    fail_once_node: str|None=None
    @field_validator("task")
    @classmethod
    def supported_task(cls,value):
        if " ".join(value.split()).casefold()!=DEMO_TASK.casefold():
            raise ValueError("This MVP supports the documented internship workflow template")
        return DEMO_TASK
    @field_validator("fail_once_node")
    @classmethod
    def supported_failure(cls,value):
        if value is not None and value not in {"planner","search.a","search.b","search.c","search","analysis","resume","evaluation"}:
            raise ValueError("Unknown fault injection node")
        return value
