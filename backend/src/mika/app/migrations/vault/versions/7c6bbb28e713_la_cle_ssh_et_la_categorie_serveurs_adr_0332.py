"""La clé SSH et la catégorie « Serveurs » (ADR 0332) : ``entries.public_key``, ``entries.fingerprint`` (en clair :
publiques) et ``entries.passphrase`` (scellée) pour la sorte « Clé SSH » ; ``categories.role``, la catégorie que le
serveur crée lui-même. Vides pour ce qui était là avant : rien ne se perd.

Revision ID: 7c6bbb28e713
Revises: d41c7e9a2b58
Create Date: 2026-12-03 00:09:16.795907
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = '7c6bbb28e713'
down_revision: str | Sequence[str] | None = 'd41c7e9a2b58'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TEXT = sa.Text().with_variant(mysql.LONGTEXT(), 'mariadb').with_variant(mysql.LONGTEXT(), 'mysql')


def upgrade() -> None:
    with op.batch_alter_table('categories', schema=None) as batch_op:
        batch_op.add_column(sa.Column('role', sa.String(length=24), server_default='', nullable=False))
    with op.batch_alter_table('entries', schema=None) as batch_op:
        batch_op.add_column(sa.Column('public_key', _TEXT, server_default='', nullable=False))
        batch_op.add_column(sa.Column('fingerprint', _TEXT, server_default='', nullable=False))
        batch_op.add_column(sa.Column('passphrase', _TEXT, server_default='', nullable=False))


def downgrade() -> None:
    with op.batch_alter_table('entries', schema=None) as batch_op:
        batch_op.drop_column('passphrase')
        batch_op.drop_column('fingerprint')
        batch_op.drop_column('public_key')
    with op.batch_alter_table('categories', schema=None) as batch_op:
        batch_op.drop_column('role')
