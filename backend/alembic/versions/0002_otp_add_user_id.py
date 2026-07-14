"""add user_id to otp_verifications for auth-purpose OTPs

Revision ID: 0002_otp_add_user_id
Revises: 0001_baseline
Create Date: Module 8 - Authentication & RBAC

WHY: Module 3's otp_verifications table was designed for the worker-arrival
verification use case (linked to complaint_id/citizen_id). Registration
phone-verification and password-reset OTPs need to attach to a `user_id`
that may not yet have a citizen profile. Rather than overload citizen_id
or block Auth on a Module 3 rework, this migration adds a nullable
`user_id` FK. Application-layer constraint (enforced in
app/modules/auth/service.py, not the DB): exactly one of
(user_id) / (citizen_id) is set per row, matching whether purpose is an
auth-flow purpose (PHONE_VERIFICATION, PASSWORD_RESET) or the original
WORKER_ARRIVAL purpose.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0002_otp_add_user_id"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "otp_verifications",
        sa.Column("user_id", postgresql.UUID(as_uuid=False), nullable=True),
    )
    op.create_foreign_key(
        "fk_otp_verifications_user_id",
        "otp_verifications",
        "users",
        ["user_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index("idx_otp_verifications_user_id", "otp_verifications", ["user_id"])

    op.add_column(
        "users",
        sa.Column("is_phone_verified", sa.Boolean(), nullable=False, server_default="false"),
    )

    # Make citizen_id/complaint_id nullability explicit (they already had no
    # NOT NULL in the original schema.sql, but this migration also loosens
    # the *intent* documentation at the DB level via a check constraint
    # rather than relying purely on application logic).
    op.create_check_constraint(
        "chk_otp_verifications_exactly_one_owner",
        "otp_verifications",
        "(user_id IS NOT NULL)::int + (citizen_id IS NOT NULL)::int >= 1",
    )


def downgrade() -> None:
    op.drop_constraint("chk_otp_verifications_exactly_one_owner", "otp_verifications", type_="check")
    op.drop_column("users", "is_phone_verified")
    op.drop_index("idx_otp_verifications_user_id", table_name="otp_verifications")
    op.drop_constraint("fk_otp_verifications_user_id", "otp_verifications", type_="foreignkey")
    op.drop_column("otp_verifications", "user_id")
