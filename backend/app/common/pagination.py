"""
app/common/pagination.py

Standard pagination query params and response envelope, used by every
list endpoint across every module so API consumers deal with one shape.
"""

from typing import Generic, TypeVar

from fastapi import Query
from pydantic import BaseModel

T = TypeVar("T")


class PageParams:
    def __init__(
        self,
        page: int = Query(1, ge=1, description="1-indexed page number"),
        page_size: int = Query(20, ge=1, le=100, description="Items per page, max 100"),
    ):
        self.page = page
        self.page_size = page_size

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


class PagedResponse(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int
    total_pages: int

    @classmethod
    def build(cls, items: list[T], total: int, params: PageParams) -> "PagedResponse[T]":
        total_pages = (total + params.page_size - 1) // params.page_size if total else 0
        return cls(items=items, total=total, page=params.page, page_size=params.page_size, total_pages=total_pages)
