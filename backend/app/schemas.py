from typing import Literal

from pydantic import BaseModel, Field


class StudySpec(BaseModel):
    product_name: str
    summary: str = Field(description="What is being tested, in 2-4 sentences, incl. price if given.")
    target_audience: str
    research_questions: list[str] = Field(description="3-6 questions the study must answer.")
    segments: list[str] = Field(description="2-4 audience segments worth comparing.")


class Persona(BaseModel):
    name: str
    age: int
    occupation: str
    location: str
    segment: str = Field(description="One of the study's segments.")
    background: str
    attitudes: str = Field(description="Values and attitudes relevant to the product category.")
    buying_behavior: str
    stance: Literal["supporter", "neutral", "skeptic"]
    speaking_style: str


class PersonaPanel(BaseModel):
    personas: list[Persona]


class ModeratorMove(BaseModel):
    question: str
    persona_indexes: list[int] = Field(description="0-based indexes of 2-5 panelists who should answer.")
    rationale: str


class PersonaScore(BaseModel):
    purchase_intent: Literal[1, 2, 3, 4, 5] = Field(description="1 = definitely not, 5 = definitely would buy.")
    willingness_to_pay: str
    top_driver: str
    top_objection: str
    quote: str = Field(description="One sentence that sums up your view, in your own voice.")
