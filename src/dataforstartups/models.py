"""Response models that also accept values added to the API after this release.

The generated models use closed enums, which reject unknown values. Here those
fields are plain strings. The generated enums are `str` enums, so
`dataset.id == DatasetSummaryId.STARTUP_DIRECTORIES` still works.
"""

from __future__ import annotations

from pydantic import Field

from ._generated import pydantic_gen as generated


class DatasetSummary(generated.DatasetSummary):
    id: str = Field(..., description="The name you use in the address.")
    schema_family: str = Field(
        ..., description="Datasets of one family have the same fields."
    )
    access: str = Field(
        ..., description="The Free plan gets 25 rows of a `paid` dataset."
    )


class DatasetDescription(generated.DatasetDescription):
    dataset: str = Field(..., description="The name you use in the address.")
    schema_family: str = Field(
        ..., description="Datasets of one family have the same fields."
    )
    access: str = Field(
        ..., description="The Free plan gets 25 rows of a `paid` dataset."
    )


class ErrorResponse(generated.ErrorResponse):
    error: str = Field(..., description="What went wrong.")
