"""
scripts/seed_permissions.py

Seeds the `permissions` and `role_permissions` tables. Module 3's schema.sql
only seeded `roles` (the 5 role names) — permissions are seeded here,
separately, since the permission set is expected to grow as each domain
module (Complaint, Assignment, Admin, ...) is built and needs new codes.
Keeping this as a standalone, idempotent script (not baked into schema.sql)
means adding a permission later is a script re-run, not a schema migration.

Run: python -m scripts.seed_permissions
"""

import asyncio

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal
from app.modules.auth.models import Permission, Role, RolePermission

# code -> description
PERMISSIONS: dict[str, str] = {
    "complaint.create": "File a new complaint",
    "complaint.view.own": "View own complaints",
    "complaint.view.ward": "View all complaints in assigned ward",
    "complaint.view.all": "View all complaints city-wide",
    "complaint.assign": "Assign a complaint to a worker",
    "complaint.approve_closure": "Approve worker-submitted closure",
    "complaint.escalate": "Manually escalate a complaint",
    "ward.boundary.upload": "Upload/replace ward boundary geometry",
    "ward.manage": "Create/edit ward records",
    "user.manage": "Create/edit/deactivate user accounts",
    "role.manage": "Manage roles and permission grants",
    "category.manage": "Manage complaint categories and SLA config",
    "audit.view": "View audit logs",
    "report.generate": "Generate PDF/Excel reports",
    "worker.job.view": "View own assigned jobs",
    "worker.job.update": "Update status/upload proof on assigned jobs",
}

# role name -> list of permission codes granted
ROLE_GRANTS: dict[str, list[str]] = {
    "CITIZEN": ["complaint.create", "complaint.view.own"],
    "COUNCILLOR": [
        "complaint.view.ward",
        "complaint.assign",
        "complaint.approve_closure",
        "report.generate",
    ],
    "WORKER": ["worker.job.view", "worker.job.update"],
    "COMMISSIONER": [
        "complaint.view.all",
        "complaint.escalate",
        "report.generate",
        "audit.view",
    ],
    "ADMIN": [
        "user.manage",
        "role.manage",
        "ward.manage",
        "ward.boundary.upload",
        "category.manage",
        "audit.view",
    ],
}


async def seed(session: AsyncSession) -> None:
    existing_codes = {
        row[0] for row in (await session.execute(select(Permission.code))).all()
    }

    code_to_id: dict[str, int] = {}
    for code, description in PERMISSIONS.items():
        if code in existing_codes:
            continue
        permission = Permission(code=code, description=description)
        session.add(permission)
        await session.flush()
        code_to_id[code] = permission.id

    # refresh full map (existing + newly created) for the grant step
    all_permissions = (await session.execute(select(Permission))).scalars().all()
    code_to_id = {p.code: p.id for p in all_permissions}

    roles = (await session.execute(select(Role))).scalars().all()
    role_name_to_id = {r.name: r.id for r in roles}

    existing_grants = {
        (row[0], row[1])
        for row in (await session.execute(select(RolePermission.role_id, RolePermission.permission_id))).all()
    }

    for role_name, codes in ROLE_GRANTS.items():
        role_id = role_name_to_id.get(role_name)
        if role_id is None:
            print(f"WARNING: role '{role_name}' not found — run schema.sql's role seed first. Skipping.")
            continue
        for code in codes:
            permission_id = code_to_id.get(code)
            if permission_id is None:
                continue
            if (role_id, permission_id) in existing_grants:
                continue
            session.add(RolePermission(role_id=role_id, permission_id=permission_id))

    await session.commit()
    print(f"Seeded {len(PERMISSIONS)} permission definitions and role grants for {len(ROLE_GRANTS)} roles.")


async def main() -> None:
    async with AsyncSessionLocal() as session:
        await seed(session)


if __name__ == "__main__":
    asyncio.run(main())
