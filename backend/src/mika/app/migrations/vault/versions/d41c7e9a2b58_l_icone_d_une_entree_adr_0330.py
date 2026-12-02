"""entries.icon : le nom de l'icône qu'on choisit pour une entrée (ADR 0330) ; vide pour ce qui était là avant (ses
initiales)

Revision ID: d41c7e9a2b58
Revises: ab987803c639
Create Date: 2026-12-02 15:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'd41c7e9a2b58'
down_revision: str | Sequence[str] | None = 'ab987803c639'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('entries', schema=None) as batch_op:
        batch_op.add_column(sa.Column('icon', sa.String(length=40), server_default='', nullable=False))


def downgrade() -> None:
    with op.batch_alter_table('entries', schema=None) as batch_op:
        batch_op.drop_column('icon')
