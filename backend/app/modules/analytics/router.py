"""
app/modules/analytics/router.py

Read-only aggregate endpoints backing the dashboards described in Module 6
(UI/UX). All queries run directly against `complaints` (no separate
data-warehouse/ETL layer at this scale — see Module 2's infra rationale)
and are TTL-cache candidates (Redis) if load becomes an issue; not cached
here to keep the reference implementation simple and honestly report real
numbers during development.
"""

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import CurrentUser, require_role
from app.modules.complaints.models import Complaint

router = APIRouter(prefix="/analytics", tags=["Analytics"])


@router.get("/ward/{ward_id}/summary", dependencies=[Depends(require_role("COUNCILLOR", "COMMISSIONER", "ADMIN"))])
async def ward_summary(ward_id: int, session: AsyncSession = Depends(get_db)):
    """Counts by status + average resolution hours for one ward — the data
    behind the Ward Dashboard / Ward Analytics pages from Module 6."""
    status_counts_stmt = (
        select(Complaint.status, func.count())
        .where(Complaint.ward_id == ward_id, Complaint.deleted_at.is_(None))
        .group_by(Complaint.status)
    )
    status_counts = dict((await session.execute(status_counts_stmt)).all())

    avg_resolution_stmt = select(
        func.avg(
            func.extract("epoch", func.coalesce(Complaint.resolved_at, func.now()) - Complaint.created_at) / 3600
        )
    ).where(Complaint.ward_id == ward_id, Complaint.deleted_at.is_(None))
    avg_resolution_hours = (await session.execute(avg_resolution_stmt)).scalar_one()

    return {
        "ward_id": ward_id,
        "status_counts": status_counts,
        "avg_resolution_hours": round(avg_resolution_hours, 1) if avg_resolution_hours else None,
    }


@router.get("/trends", dependencies=[Depends(require_role("COUNCILLOR", "COMMISSIONER", "ADMIN"))])
async def complaint_trends(
    days: int = Query(default=30, ge=1, le=365),
    ward_id: int | None = None,
    session: AsyncSession = Depends(get_db),
):
    """Daily complaint volume for the last N days — Complaint Trends chart."""
    since = datetime.now(timezone.utc) - timedelta(days=days)
    conditions = [Complaint.created_at >= since, Complaint.deleted_at.is_(None)]
    if ward_id is not None:
        conditions.append(Complaint.ward_id == ward_id)

    stmt = (
        select(func.date_trunc("day", Complaint.created_at).label("day"), func.count())
        .where(*conditions)
        .group_by(text("day"))
        .order_by(text("day"))
    )
    rows = (await session.execute(stmt)).all()
    return {"days": [{"date": row[0].date().isoformat(), "count": row[1]} for row in rows]}


@router.get("/categories/breakdown", dependencies=[Depends(require_role("COUNCILLOR", "COMMISSIONER", "ADMIN"))])
async def category_breakdown(ward_id: int | None = None, session: AsyncSession = Depends(get_db)):
    conditions = [Complaint.deleted_at.is_(None)]
    if ward_id is not None:
        conditions.append(Complaint.ward_id == ward_id)
    stmt = select(Complaint.category_id, func.count()).where(*conditions).group_by(Complaint.category_id)
    rows = (await session.execute(stmt)).all()
    return {"categories": [{"category_id": row[0], "count": row[1]} for row in rows]}


@router.get("/heatmap", dependencies=[Depends(require_role("COMMISSIONER", "ADMIN"))])
async def heatmap(
    days: int = Query(default=90, ge=1, le=365),
    grid_size: float = Query(default=0.005, ge=0.0005, le=0.05),
    session: AsyncSession = Depends(get_db),
):
    """City-wide density grid — Module 5, section 5's precomputed heatmap
    query, exposed here as the endpoint the frontend map layer consumes."""
    since = datetime.now(timezone.utc) - timedelta(days=days)
    stmt = text(
        """
        SELECT
          ST_SnapToGrid(geom, :grid_size) AS grid_cell,
          category_id,
          COUNT(*) AS complaint_count,
          AVG(EXTRACT(EPOCH FROM (COALESCE(resolved_at, now()) - created_at))/3600) AS avg_resolution_hours
        FROM complaints
        WHERE deleted_at IS NULL AND created_at > :since
        GROUP BY grid_cell, category_id
        """
    )
    rows = (await session.execute(stmt, {"grid_size": grid_size, "since": since})).all()
    return {
        "cells": [
            {
                "cell_wkt": str(row.grid_cell),
                "category_id": row.category_id,
                "count": row.complaint_count,
                "avg_resolution_hours": round(row.avg_resolution_hours, 1) if row.avg_resolution_hours else None,
            }
            for row in rows
        ]
    }


@router.get("/commissioner/city-wide", dependencies=[Depends(require_role("COMMISSIONER", "ADMIN"))])
async def city_wide_summary(session: AsyncSession = Depends(get_db)):
    """Top-level counts for the Commissioner's City-Wide Dashboard landing view."""
    total_stmt = select(func.count()).select_from(Complaint).where(Complaint.deleted_at.is_(None))
    escalated_stmt = select(func.count()).select_from(Complaint).where(
        Complaint.status == "ESCALATED", Complaint.deleted_at.is_(None)
    )
    resolved_this_month_stmt = select(func.count()).select_from(Complaint).where(
        Complaint.status == "RESOLVED",
        Complaint.resolved_at >= datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0),
        Complaint.deleted_at.is_(None),
    )
    total = (await session.execute(total_stmt)).scalar_one()
    escalated = (await session.execute(escalated_stmt)).scalar_one()
    resolved_this_month = (await session.execute(resolved_this_month_stmt)).scalar_one()

    return {"total_complaints": total, "currently_escalated": escalated, "resolved_this_month": resolved_this_month}
