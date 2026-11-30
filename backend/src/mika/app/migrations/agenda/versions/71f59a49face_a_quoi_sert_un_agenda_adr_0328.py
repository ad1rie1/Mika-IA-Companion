"""À quoi sert un agenda (ADR 0328) : ``calendars.about``, la description qu'un propriétaire écrit pour Mika. Elle
naît vide pour chaque agenda déjà là ; rien ne vient du fournisseur.

Revision ID: 71f59a49face
Revises: f4a1c8e2d93b
Create Date: 2026-11-30 20:35:51.878235
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = '71f59a49face'
down_revision: str | Sequence[str] | None = 'f4a1c8e2d93b'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TEXT = sa.Text().with_variant(mysql.LONGTEXT(), 'mariadb').with_variant(mysql.LONGTEXT(), 'mysql')


def upgrade() -> None:
    with op.batch_alter_table('calendars', schema=None) as batch_op:
        batch_op.add_column(sa.Column('about', _TEXT, server_default='', nullable=False))


def downgrade() -> None:
    with op.batch_alter_table('calendars', schema=None) as batch_op:
        batch_op.drop_column('about')
