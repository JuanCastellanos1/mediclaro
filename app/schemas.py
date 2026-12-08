from typing import Literal

from pydantic import BaseModel, model_validator

Confidence = Literal["high", "medium", "low"]


class FieldValue(BaseModel):
    value: str | None
    confidence: Confidence
    unreadable: bool

    @model_validator(mode="after")
    def clear_value_when_unreadable(self) -> "FieldValue":
        if self.unreadable:
            self.value = None
        return self


class PrescriptionLine(BaseModel):
    line_no: int
    name_as_written: FieldValue
    active_ingredient: FieldValue
    strength: FieldValue
    form: FieldValue
    dose: FieldValue
    frequency: FieldValue
    duration: FieldValue
    instructions: FieldValue


class BoxReading(BaseModel):
    image_index: int
    brand_name: FieldValue
    active_ingredient: FieldValue
    strength: FieldValue
    form: FieldValue
    units_per_box: FieldValue
    registro_sanitario: FieldValue
    lab: FieldValue


class UnusableImage(BaseModel):
    image_index: int
    reason: str


class ExtractionResult(BaseModel):
    prescription_image_index: int | None
    prescription_lines: list[PrescriptionLine]
    boxes: list[BoxReading]
    unusable_images: list[UnusableImage]
