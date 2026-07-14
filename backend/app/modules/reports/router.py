"""
app/modules/reports/router.py

Generates downloadable PDF/Excel reports (Ward Report, Monthly Report) —
the Reports pages from Module 6. Uses reportlab for PDF, openpyxl for Excel;
both are pure-Python, no external binary dependency (unlike e.g. wkhtmltopdf),
which matters for a Docker image that already has enough native deps
(GDAL, etc. — see backend/Dockerfile).
"""

import io
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm
from reportlab.pdfgen import canvas
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import require_role
from app.modules.complaints.models import Complaint

router = APIRouter(prefix="/reports", tags=["Reports"])


async def _ward_report_rows(session: AsyncSession, ward_id: int, since: datetime):
    stmt = select(Complaint).where(
        Complaint.ward_id == ward_id, Complaint.created_at >= since, Complaint.deleted_at.is_(None)
    ).order_by(Complaint.created_at.desc())
    return list((await session.execute(stmt)).scalars().all())


@router.get("/ward/{ward_id}/pdf", dependencies=[Depends(require_role("COUNCILLOR", "COMMISSIONER", "ADMIN"))])
async def ward_report_pdf(
    ward_id: int, days: int = Query(default=30, ge=1, le=365), session: AsyncSession = Depends(get_db)
):
    since = datetime.now(timezone.utc) - timedelta(days=days)
    complaints = await _ward_report_rows(session, ward_id, since)

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4

    pdf.setFont("Helvetica-Bold", 16)
    pdf.drawString(2 * cm, height - 2 * cm, f"Ward {ward_id} Complaint Report")
    pdf.setFont("Helvetica", 10)
    pdf.drawString(2 * cm, height - 2.7 * cm, f"Period: last {days} days · Generated {datetime.now(timezone.utc).date()}")
    pdf.drawString(2 * cm, height - 3.3 * cm, f"Total complaints: {len(complaints)}")

    y = height - 4.5 * cm
    pdf.setFont("Helvetica-Bold", 9)
    pdf.drawString(2 * cm, y, "Status")
    pdf.drawString(6 * cm, y, "Priority")
    pdf.drawString(10 * cm, y, "Filed")
    pdf.drawString(14 * cm, y, "Complaint ID")
    pdf.setFont("Helvetica", 8)

    for complaint in complaints[:40]:  # first page-worth; production would paginate across pages
        y -= 0.6 * cm
        if y < 2 * cm:
            pdf.showPage()
            y = height - 2 * cm
        pdf.drawString(2 * cm, y, complaint.status)
        pdf.drawString(6 * cm, y, complaint.priority)
        pdf.drawString(10 * cm, y, complaint.created_at.strftime("%Y-%m-%d"))
        pdf.drawString(14 * cm, y, str(complaint.id)[:8])

    pdf.save()
    buffer.seek(0)
    return StreamingResponse(
        buffer, media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=ward_{ward_id}_report.pdf"},
    )


@router.get("/ward/{ward_id}/excel", dependencies=[Depends(require_role("COUNCILLOR", "COMMISSIONER", "ADMIN"))])
async def ward_report_excel(
    ward_id: int, days: int = Query(default=30, ge=1, le=365), session: AsyncSession = Depends(get_db)
):
    since = datetime.now(timezone.utc) - timedelta(days=days)
    complaints = await _ward_report_rows(session, ward_id, since)

    wb = Workbook()
    ws = wb.active
    ws.title = f"Ward {ward_id}"
    ws.append(["Complaint ID", "Status", "Priority", "Category ID", "Filed At", "Resolved At"])
    for c in complaints:
        ws.append([
            str(c.id), c.status, c.priority, c.category_id,
            c.created_at.strftime("%Y-%m-%d %H:%M"),
            c.resolved_at.strftime("%Y-%m-%d %H:%M") if c.resolved_at else "",
        ])

    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return StreamingResponse(
        buffer, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename=ward_{ward_id}_report.xlsx"},
    )
