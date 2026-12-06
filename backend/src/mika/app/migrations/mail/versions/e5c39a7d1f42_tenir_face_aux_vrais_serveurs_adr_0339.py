"""folders.special, folders.error, folders.flags_at, folders.checked : l'attribut special-use d'un dossier (un dossier
de copies, comme « Tous les messages », n'est ni gardé en entier ni montré deux fois), sa dernière panne à lui seul, où
en est la relecture des drapeaux de ses mails plus anciens, quand ses UID ont été comparés à ceux du serveur ;
folders.refused, folders.given_up : les mails que le serveur refuse de rendre, à redemander, et combien ont été
abandonnés ; status.missing : les dossiers relevés que le serveur n'a plus ; sent.refused : les destinataires qu'un serveur d'envoi
a refusés (ADR 0339). Un dossier d'avant n'a ni attribut ni panne : la liste suivante les dit

Revision ID: e5c39a7d1f42
Revises: adb86505dc3b
Create Date: 2026-12-06 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = 'e5c39a7d1f42'
down_revision: str | Sequence[str] | None = 'adb86505dc3b'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LONG = sa.Text().with_variant(mysql.LONGTEXT(), 'mariadb').with_variant(mysql.LONGTEXT(), 'mysql')


def upgrade() -> None:
    with op.batch_alter_table('folders', schema=None) as batch_op:
        batch_op.add_column(sa.Column('special', sa.String(length=16), server_default='', nullable=False))
        batch_op.add_column(sa.Column('error', LONG, server_default='', nullable=False))
        batch_op.add_column(sa.Column('flags_at', sa.BigInteger(), server_default='0', nullable=False))
        batch_op.add_column(sa.Column('checked', sa.BigInteger(), server_default='0', nullable=False))
        batch_op.add_column(sa.Column('refused', LONG, server_default='', nullable=False))
        batch_op.add_column(sa.Column('given_up', sa.BigInteger(), server_default='0', nullable=False))
    with op.batch_alter_table('status', schema=None) as batch_op:
        batch_op.add_column(sa.Column('missing', LONG, server_default='', nullable=False))
    with op.batch_alter_table('sent', schema=None) as batch_op:
        batch_op.add_column(sa.Column('refused', LONG, server_default='', nullable=False))


def downgrade() -> None:
    with op.batch_alter_table('sent', schema=None) as batch_op:
        batch_op.drop_column('refused')
    with op.batch_alter_table('status', schema=None) as batch_op:
        batch_op.drop_column('missing')
    with op.batch_alter_table('folders', schema=None) as batch_op:
        batch_op.drop_column('given_up')
        batch_op.drop_column('refused')
        batch_op.drop_column('checked')
        batch_op.drop_column('flags_at')
        batch_op.drop_column('error')
        batch_op.drop_column('special')
