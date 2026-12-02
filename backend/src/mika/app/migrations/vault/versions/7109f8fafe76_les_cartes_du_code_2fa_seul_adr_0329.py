"""cards.code : une carte qui ne tend que le code 2FA du moment, pas l'entrée (ADR 0329, lot B2) ; faux pour ce
qui était là avant

Revision ID: 7109f8fafe76
Revises: 06fc8c418a42
Create Date: 2026-12-01 12:09:20.086206
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '7109f8fafe76'
down_revision: str | Sequence[str] | None = '06fc8c418a42'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('cards', schema=None) as batch_op:
        batch_op.add_column(sa.Column('code', sa.Boolean(), server_default=sa.false(), nullable=False))


def downgrade() -> None:
    with op.batch_alter_table('cards', schema=None) as batch_op:
        batch_op.drop_column('code')
