import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

ACTIVE_DESK = "kind = 'desk' AND status = 'active'"


def upgrade() -> None:
    op.create_table(
        "member",
        sa.Column("entra_object_id", sa.Text, primary_key=True),
        sa.Column("email", sa.Text, nullable=False),
        sa.Column("display_name", sa.Text, nullable=False),
        sa.Column("last_seen", sa.Text, nullable=False),
    )
    op.create_table(
        "booking",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("space_id", sa.Text, nullable=False),
        sa.Column("owner", sa.Text, nullable=False),
        sa.Column("local_date", sa.Text, nullable=False),
        sa.Column("starts_at", sa.Text),
        sa.Column("ends_at", sa.Text),
        sa.Column("status", sa.Text, nullable=False, server_default="active"),
        sa.Column("cancelled_by", sa.Text),
        sa.Column("created_at", sa.Text, nullable=False),
        sa.Column("cancelled_at", sa.Text),
        sa.CheckConstraint("kind IN ('desk', 'room')", name="booking_kind"),
        sa.CheckConstraint("status IN ('active', 'cancelled')", name="booking_status"),
    )
    op.create_index(
        "booking_one_active_desk_booking_per_desk_per_date",
        "booking",
        ["space_id", "local_date"],
        unique=True,
        sqlite_where=sa.text(ACTIVE_DESK),
    )
    op.create_index(
        "booking_one_active_desk_booking_per_member_per_date",
        "booking",
        ["owner", "local_date"],
        unique=True,
        sqlite_where=sa.text(ACTIVE_DESK),
    )
    op.create_table(
        "block",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("scope", sa.Text, nullable=False),
        sa.Column("from_date", sa.Text, nullable=False),
        sa.Column("to_date", sa.Text, nullable=False),
        sa.Column("created_by", sa.Text, nullable=False),
        sa.Column("created_at", sa.Text, nullable=False),
        sa.Column("lifted_at", sa.Text),
    )


def downgrade() -> None:
    op.drop_table("block")
    op.drop_table("booking")
    op.drop_table("member")
