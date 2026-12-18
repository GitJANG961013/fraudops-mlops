"""The aggregate payload returned by the Airflow drift monitor."""

from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, Field, StringConstraints, model_validator


Count = Annotated[int, Field(strict=True, ge=0)]
Rate = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]


class Window(BaseModel):
    start: AwareDatetime
    end: AwareDatetime
    rows: Count

    @model_validator(mode="after")
    def check_order(self):
        if self.end <= self.start:
            raise ValueError("Window end must follow start")
        return self


class Distribution(BaseModel):
    field: Label
    method: Label
    value: Annotated[float, Field(allow_inf_nan=False)] | None
    threshold: Annotated[float, Field(allow_inf_nan=False)] | None
    state: Literal["stable", "drifted", "insufficient_data"]

    @model_validator(mode="after")
    def check_measurement(self):
        if self.state != "insufficient_data" and (self.value is None or self.threshold is None):
            raise ValueError("A distribution result requires a value and threshold")
        return self


class RecallPoint(BaseModel):
    window: Window
    confirmed_rows: Count
    confirmed_fraud: Count
    recall_at_71: Rate | None = None
    recall_at_81: Rate | None
    state: Literal["available", "label_pending", "insufficient_labels"]

    @model_validator(mode="after")
    def check_label_coverage(self):
        if not self.confirmed_fraud <= self.confirmed_rows <= self.window.rows:
            raise ValueError("Invalid confirmed label counts")
        if self.state == "available" and (not self.confirmed_fraud or self.recall_at_81 is None):
            raise ValueError("Recall requires confirmed fraud and a measured value")
        if self.state != "available" and (self.recall_at_71 is not None or self.recall_at_81 is not None):
            raise ValueError("Unavailable recall must be null")
        return self


class DriftReport(BaseModel):
    schema_version: Literal[1]
    model_version: Label
    baseline: Window
    current: Window
    distribution: Annotated[list[Distribution], Field(max_length=500)]
    recall_trend: Annotated[list[RecallPoint], Field(max_length=100)]

    @model_validator(mode="after")
    def check_window_overlap(self):
        if self.baseline.end > self.current.start:
            raise ValueError("Baseline and current windows must not overlap")
        return self
