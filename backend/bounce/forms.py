from datetime import date
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints, field_validator

from .constants import Feed, Mount


class Suggestion(BaseModel):
    training_group: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=50)]
    mount_point: Mount
    feed: Feed


class PlanOrder(BaseModel):
    lesson_date: date
    period: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10)]
    training_group: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=50)]
    mount_point: Mount
    feed: Feed
    zones: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=15)]] = Field(min_length=1, max_length=12)

    @field_validator('zones')
    @classmethod
    def unique_zones(cls, value):
        codes = [code for code in value if code]
        if len(set(codes)) != len(codes):
            raise ValueError('练球顺序里同一落点只能出现一次。')
        return codes


class Landing(BaseModel):
    observed_x: float = Field(ge=-20, le=170, allow_inf_nan=False)
    observed_y: float = Field(ge=-100, le=100, allow_inf_nan=False)


class Handover(BaseModel):
    coach: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]
