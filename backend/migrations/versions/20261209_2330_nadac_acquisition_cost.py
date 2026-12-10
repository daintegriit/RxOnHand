"""nadac acquisition cost on drugs

Revision ID: e9b4c20d7f16
Revises: c47f10ab93de
Create Date: 2026-12-09 23:30:11.004512

Hand-written for the same reason as the last one: autogenerate emits a
non-nullable column with no server default for the two string fields, which
fails against a table that already holds drugs.

nadac_per_unit is deliberately nullable rather than defaulting to 0.0. Null
means "CMS publishes no acquisition cost for this NDC", which is a real and
common state -- NADAC covers what the retail survey reaches. Zero would mean
the drug is free.
"""
from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel  # noqa: F401
from alembic import op

revision: str = 'e9b4c20d7f16'
down_revision: str | None = 'c47f10ab93de'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('drug', schema=None) as batch_op:
        batch_op.add_column(sa.Column('nadac_per_unit', sa.Float(), nullable=True))
        batch_op.add_column(
            sa.Column('nadac_pricing_unit', sqlmodel.sql.sqltypes.AutoString(),
                      nullable=False, server_default='')
        )
        batch_op.add_column(
            sa.Column('nadac_effective', sqlmodel.sql.sqltypes.AutoString(),
                      nullable=False, server_default='')
        )


def downgrade() -> None:
    with op.batch_alter_table('drug', schema=None) as batch_op:
        batch_op.drop_column('nadac_effective')
        batch_op.drop_column('nadac_pricing_unit')
        batch_op.drop_column('nadac_per_unit')
