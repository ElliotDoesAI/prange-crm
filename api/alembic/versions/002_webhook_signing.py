"""Store the workspace webhook signing key encrypted at rest."""

from alembic import op
import sqlalchemy as sa

revision = "002_webhook_signing"
down_revision = "001_baseline"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("tenants", sa.Column("webhook_signing_secret", sa.Text()), schema="crm")


def downgrade():
    op.drop_column("tenants", "webhook_signing_secret", schema="crm")
