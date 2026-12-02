"""links.uses, links.used : combien de fois la valeur d'une entrée est partie par une app ou un service, et la
dernière (ADR 0329, lot C) ; zéro pour ce qui était là avant

Revision ID: ab987803c639
Revises: 7109f8fafe76
Create Date: 2026-12-01 14:10:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'ab987803c639'
down_revision: str | Sequence[str] | None = '7109f8fafe76'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('links', schema=None) as batch_op:
        batch_op.add_column(sa.Column('uses', sa.BigInteger(), server_default=sa.text('0'), nullable=False))
        batch_op.add_column(sa.Column('used', sa.BigInteger(), server_default=sa.text('0'), nullable=False))


def downgrade() -> None:
    with op.batch_alter_table('links', schema=None) as batch_op:
        batch_op.drop_column('used')
        batch_op.drop_column('uses')
