"""
app/modules/departments/schemas.py

Request/response contracts for the Departments module. Kept separate from
models.py deliberately — API shape and DB shape are allowed to diverge
(e.g. we may hide internal columns or reshape output) without that pressure
ever leaking back into the ORM model.
"""

from pydantic import BaseModel, Field

from app.common.base_schema import TimestampedSchema


class DepartmentCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    description: str | None = Field(default=None, max_length=2000)


class DepartmentUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=100)
    description: str | None = Field(default=None, max_length=2000)


class DepartmentRead(TimestampedSchema):
    id: int
    name: str
    description: str | None
