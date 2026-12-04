"""Ce que la machine dit d'elle, et l'accord d'une commande (ADR 0333) : ``machines.banner`` et ``machines.address``
(sa bannière SSH et l'adresse jointe, lues de sa dernière connexion, sa clé d'hôte confirmée) ; ``commands.grant``
(comment une commande de Mika a été accordée : une carte, une procédure, 30 min). Vides pour ce qui était là avant.

Revision ID: 0b6d2976845e
Revises: d9118fa37e97
Create Date: 2026-12-04 16:07:30.431323
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0b6d2976845e'
down_revision: str | Sequence[str] | None = 'd9118fa37e97'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('commands', schema=None) as batch_op:
        batch_op.add_column(sa.Column('grant', sa.String(length=24), server_default='', nullable=False))
    with op.batch_alter_table('machines', schema=None) as batch_op:
        batch_op.add_column(sa.Column('banner', sa.String(length=255), server_default='', nullable=False))
        batch_op.add_column(sa.Column('address', sa.String(length=64), server_default='', nullable=False))


def downgrade() -> None:
    with op.batch_alter_table('machines', schema=None) as batch_op:
        batch_op.drop_column('address')
        batch_op.drop_column('banner')
    with op.batch_alter_table('commands', schema=None) as batch_op:
        batch_op.drop_column('grant')
