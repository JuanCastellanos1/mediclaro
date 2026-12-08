from typing import Literal

from pydantic import BaseModel, Field, model_validator

Confidence = Literal["high", "medium", "low"]


class FieldValue(BaseModel):
    value: str | None = Field(
        description="Text exactly as written, or null if absent or unreadable."
    )
    confidence: Confidence = Field(
        description=(
            "high only when every character is clear; medium if legible but "
            "ambiguous; low if guessed from partial strokes."
        )
    )
    unreadable: bool = Field(
        description="true when the text is present but cannot be read; then value is null."
    )

    @model_validator(mode="after")
    def clear_value_when_unreadable(self) -> "FieldValue":
        if self.unreadable:
            self.value = None
        return self


class PrescriptionLine(BaseModel):
    line_no: int = Field(
        description="Order of the medicine on the paper, starting at 1."
    )
    name_as_written: FieldValue = Field(
        description=(
            "Medicine name exactly as written on the line, including brand and "
            "salt words (e.g. 'LOSARTÁN POTÁSICO'). Without strength or form."
        )
    )
    active_ingredient: FieldValue = Field(
        description=(
            "Generic name only if it is printed or written separately on the "
            "page; otherwise value null, unreadable false."
        )
    )
    strength: FieldValue = Field(
        description="Amount per unit as written, e.g. '50 mg', '500 mg/5 mL'."
    )
    form: FieldValue = Field(
        description="Pharmaceutical form as written, e.g. 'tableta', 'cápsula', 'jarabe'."
    )
    dose: FieldValue = Field(
        description="How much to take each time, e.g. '1 tableta', '10 mL'. Not a schedule pattern."
    )
    frequency: FieldValue = Field(
        description=(
            "How often, copied verbatim: e.g. 'cada 8 horas', 'c/12h', "
            "'una vez al día', '1 vez al día en la noche'. Morning-noon-night "
            "patterns like '1-0-1' or '1-1-1' are frequency, not dose."
        )
    )
    duration: FieldValue = Field(
        description="How long, as written, e.g. '30 días', '5 días', 'permanente'. null if not written."
    )
    instructions: FieldValue = Field(
        description=(
            "Conditions for taking it as written, e.g. 'con las comidas', "
            "'en ayunas', 'si hay dolor', 'según INR'. Exclude dispensing "
            "quantities such as 'Cant: #60' or '#30'."
        )
    )


class BoxReading(BaseModel):
    image_index: int = Field(
        description="0-based index of the image that shows this box."
    )
    brand_name: FieldValue = Field(
        description="Nombre comercial impreso en la caja, p. ej. 'Losartán MK'."
    )
    active_ingredient: FieldValue = Field(
        description="Principio activo o nombre genérico impreso en la caja, p. ej. 'Losartán potásico'."
    )
    strength: FieldValue = Field(
        description="Concentración por unidad impresa en la caja, p. ej. '50 mg', '500 mg/5 mL'."
    )
    form: FieldValue = Field(
        description="Forma farmacéutica impresa en la caja, p. ej. 'tableta', 'cápsula', 'jarabe'."
    )
    units_per_box: FieldValue = Field(
        description="Number of units in the box as printed, e.g. '30 tabletas'."
    )
    registro_sanitario: FieldValue = Field(
        description="Sanitary registration exactly as printed, e.g. 'INVIMA 2019M-0012345-R1'."
    )
    lab: FieldValue = Field(
        description="Laboratorio o titular impreso en la caja, p. ej. 'Tecnoquímicas', 'MK'."
    )


class UnusableImage(BaseModel):
    image_index: int
    reason: str


class ExtractionResult(BaseModel):
    prescription_image_index: int | None = Field(
        description="Index of the image that is the prescription, or null."
    )
    prescription_lines: list[PrescriptionLine]
    boxes: list[BoxReading]
    unusable_images: list[UnusableImage] = Field(
        description="Images that are neither a prescription nor a medicine box/blister."
    )
