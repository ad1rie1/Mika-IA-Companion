"""Les échanges par un relais (ADR 0395) : ``measures.asked`` et ``measures.said``, ce qu'une requête ou un dialogue a
demandé et ce qu'il a rendu, masqués (JSON). Vides pour un ping, un scan.

Revision ID: c4d90e6b7a21
Revises: 7c1e5a90d3b8
Create Date: 2026-12-24 17:30:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = 'c4d90e6b7a21'
down_revision: str | Sequence[str] | None = '7c1e5a90d3b8'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _long() -> sa.types.TypeEngine[str]:
    return sa.Text().with_variant(mysql.LONGTEXT(), 'mariadb').with_variant(mysql.LONGTEXT(), 'mysql')


def upgrade() -> None:
    with op.batch_alter_table('measures', schema=None) as batch_op:
        batch_op.add_column(sa.Column('asked', _long(), nullable=False, server_default=''))
        batch_op.add_column(sa.Column('said', _long(), nullable=False, server_default=''))


def downgrade() -> None:
    with op.batch_alter_table('measures', schema=None) as batch_op:
        batch_op.drop_column('said')
        batch_op.drop_column('asked')
