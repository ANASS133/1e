"""Keep sandbox payment totals separate from real payments."""

import sqlalchemy as sa
from alembic import op

revision = "51c89cb1f990"
down_revision = "371e21c821cd"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "donations", sa.Column("live_mode", sa.Boolean(), nullable=False, server_default=sa.false())
    )


def downgrade():
    op.drop_column("donations", "live_mode")
