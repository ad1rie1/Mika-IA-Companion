"""Le zip d'un relais (ADR 0392) : quand celui qui porte sa clé d'aujourd'hui a été fait, et pour quel système.

Revision ID: 7c1e5a90d3b8
Revises: 46b7cc3ec629
Create Date: 2026-12-23 19:20:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '7c1e5a90d3b8'
down_revision: str | Sequence[str] | None = '46b7cc3ec629'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('relays', schema=None) as batch_op:
        batch_op.add_column(sa.Column('packed', sa.BigInteger(), nullable=False, server_default='0'))
        batch_op.add_column(sa.Column('packed_for', sa.String(length=24), nullable=False, server_default=''))


def downgrade() -> None:
    with op.batch_alter_table('relays', schema=None) as batch_op:
        batch_op.drop_column('packed_for')
        batch_op.drop_column('packed')
