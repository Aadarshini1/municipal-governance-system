"""
app/common/base_schema.py

Shared Pydantic building blocks so every module's schemas.py stays small
and consistent instead of redefining timestamp fields and config per module.
"""

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class ORMBaseModel(BaseModel):
    """Base for any schema that reads directly from a SQLAlchemy ORM instance."""
    model_config = ConfigDict(from_attributes=True)


class TimestampedSchema(ORMBaseModel):
    created_at: datetime
    updated_at: datetime
