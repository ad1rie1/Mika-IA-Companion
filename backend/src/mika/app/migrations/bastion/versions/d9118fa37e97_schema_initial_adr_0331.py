"""Le schéma initial du bastion (ADR 0331–0334) : ses machines, leurs comptes, leurs clés d'hôte, leurs partages,
leurs commandes sensibles, leurs sessions et leurs commandes, leurs procédures.

Revision ID: d9118fa37e97
Revises:
Create Date: 2026-12-03 00:09:14.976478
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = 'd9118fa37e97'
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('accounts',
    sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), nullable=False),
    sa.Column('machine', sa.BigInteger(), nullable=False),
    sa.Column('user', sa.String(length=64), nullable=False),
    sa.Column('entry', sa.BigInteger(), nullable=False),
    sa.Column('people_only', sa.Boolean(), nullable=False),
    sa.Column('note', sa.Text().with_variant(mysql.LONGTEXT(), 'mariadb').with_variant(mysql.LONGTEXT(), 'mysql'), nullable=False),
    sa.Column('created', sa.BigInteger(), nullable=False),
    sa.Column('used', sa.BigInteger(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_accounts')),
    sa.UniqueConstraint('machine', 'user', name='uq_accounts_machine_user'),
    mariadb_charset='utf8mb4',
    mariadb_collate='utf8mb4_nopad_bin',
    mariadb_engine='InnoDB',
    sqlite_autoincrement=True,  # un numéro cité ne sert qu'une fois
    )
    with op.batch_alter_table('accounts', schema=None) as batch_op:
        batch_op.create_index('ix_accounts_entry', ['entry'], unique=False)

    op.create_table('commands',
    sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), nullable=False),
    sa.Column('session', sa.BigInteger(), nullable=False),
    sa.Column('machine', sa.BigInteger(), nullable=False),
    sa.Column('who', sa.String(length=400), nullable=False),
    sa.Column('at', sa.BigInteger(), nullable=False),
    sa.Column('text', sa.Text().with_variant(mysql.LONGTEXT(), 'mariadb').with_variant(mysql.LONGTEXT(), 'mysql'), nullable=False),
    sa.Column('source', sa.String(length=24), nullable=False),
    sa.Column('exit_status', sa.BigInteger(), nullable=True),
    sa.Column('duration_us', sa.BigInteger(), nullable=False),
    sa.Column('output', sa.Text().with_variant(mysql.LONGTEXT(), 'mariadb').with_variant(mysql.LONGTEXT(), 'mysql'), nullable=False),
    sa.Column('sensitive', sa.Text().with_variant(mysql.LONGTEXT(), 'mariadb').with_variant(mysql.LONGTEXT(), 'mysql'), nullable=False),
    sa.Column('granted_by', sa.String(length=400), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_commands')),
    mariadb_charset='utf8mb4',
    mariadb_collate='utf8mb4_nopad_bin',
    mariadb_engine='InnoDB',
    sqlite_autoincrement=True,  # un numéro cité ne sert qu'une fois
    )
    with op.batch_alter_table('commands', schema=None) as batch_op:
        batch_op.create_index('ix_commands_machine_at', ['machine', 'at'], unique=False)
        batch_op.create_index('ix_commands_session', ['session'], unique=False)
        batch_op.create_index('ix_commands_who_at', ['who', 'at'], unique=False)

    op.create_table('host_keys',
    sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), nullable=False),
    sa.Column('machine', sa.BigInteger(), nullable=False),
    sa.Column('algorithm', sa.String(length=60), nullable=False),
    sa.Column('fingerprint', sa.String(length=120), nullable=False),
    sa.Column('state', sa.String(length=24), nullable=False),
    sa.Column('seen', sa.BigInteger(), nullable=False),
    sa.Column('last_seen', sa.BigInteger(), nullable=False),
    sa.Column('decided_by', sa.String(length=400), nullable=False),
    sa.Column('decided_at', sa.BigInteger(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_host_keys')),
    sa.UniqueConstraint('machine', 'fingerprint', name='uq_host_keys_machine_fingerprint'),
    mariadb_charset='utf8mb4',
    mariadb_collate='utf8mb4_nopad_bin',
    mariadb_engine='InnoDB',
    sqlite_autoincrement=True,  # un numéro cité ne sert qu'une fois
    )
    op.create_table('machines',
    sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), nullable=False),
    sa.Column('owner', sa.String(length=400), nullable=False),
    sa.Column('key', sa.String(length=60), nullable=False),
    sa.Column('name', sa.Text().with_variant(mysql.LONGTEXT(), 'mariadb').with_variant(mysql.LONGTEXT(), 'mysql'), nullable=False),
    sa.Column('host', sa.String(length=253), nullable=False),
    sa.Column('port', sa.BigInteger(), nullable=False),
    sa.Column('purpose', sa.Text().with_variant(mysql.LONGTEXT(), 'mariadb').with_variant(mysql.LONGTEXT(), 'mysql'), nullable=False),
    sa.Column('tags', sa.Text().with_variant(mysql.LONGTEXT(), 'mariadb').with_variant(mysql.LONGTEXT(), 'mysql'), nullable=False),
    sa.Column('routes', sa.Text().with_variant(mysql.LONGTEXT(), 'mariadb').with_variant(mysql.LONGTEXT(), 'mysql'), nullable=False),
    sa.Column('level', sa.String(length=24), nullable=False),
    sa.Column('local_open', sa.Boolean(), nullable=False),
    sa.Column('local_by', sa.String(length=400), nullable=False),
    sa.Column('local_at', sa.BigInteger(), nullable=False),
    sa.Column('created', sa.BigInteger(), nullable=False),
    sa.Column('updated', sa.BigInteger(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_machines')),
    sa.UniqueConstraint('owner', 'key', name='uq_machines_owner_key'),
    mariadb_charset='utf8mb4',
    mariadb_collate='utf8mb4_nopad_bin',
    mariadb_engine='InnoDB',
    sqlite_autoincrement=True,  # un numéro cité ne sert qu'une fois
    )
    op.create_table('procedures',
    sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), nullable=False),
    sa.Column('machine', sa.BigInteger(), nullable=False),
    sa.Column('name', sa.Text().with_variant(mysql.LONGTEXT(), 'mariadb').with_variant(mysql.LONGTEXT(), 'mysql'), nullable=False),
    sa.Column('steps', sa.Text().with_variant(mysql.LONGTEXT(), 'mariadb').with_variant(mysql.LONGTEXT(), 'mysql'), nullable=False),
    sa.Column('account', sa.BigInteger(), nullable=False),
    sa.Column('state', sa.String(length=24), nullable=False),
    sa.Column('proposed_by', sa.String(length=400), nullable=False),
    sa.Column('validated_by', sa.String(length=400), nullable=False),
    sa.Column('validated_at', sa.BigInteger(), nullable=False),
    sa.Column('daily_at', sa.BigInteger(), nullable=True),
    sa.Column('why', sa.Text().with_variant(mysql.LONGTEXT(), 'mariadb').with_variant(mysql.LONGTEXT(), 'mysql'), nullable=False),
    sa.Column('created', sa.BigInteger(), nullable=False),
    sa.Column('updated', sa.BigInteger(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_procedures')),
    mariadb_charset='utf8mb4',
    mariadb_collate='utf8mb4_nopad_bin',
    mariadb_engine='InnoDB',
    sqlite_autoincrement=True,  # un numéro cité ne sert qu'une fois
    )
    with op.batch_alter_table('procedures', schema=None) as batch_op:
        batch_op.create_index('ix_procedures_machine', ['machine'], unique=False)

    op.create_table('sensitive',
    sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), nullable=False),
    sa.Column('machine', sa.BigInteger(), nullable=False),
    sa.Column('pattern', sa.Text().with_variant(mysql.LONGTEXT(), 'mariadb').with_variant(mysql.LONGTEXT(), 'mysql'), nullable=False),
    sa.Column('removed', sa.Boolean(), nullable=False),
    sa.Column('why', sa.Text().with_variant(mysql.LONGTEXT(), 'mariadb').with_variant(mysql.LONGTEXT(), 'mysql'), nullable=False),
    sa.Column('created', sa.BigInteger(), nullable=False),
    sa.Column('actor', sa.String(length=400), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_sensitive')),
    mariadb_charset='utf8mb4',
    mariadb_collate='utf8mb4_nopad_bin',
    mariadb_engine='InnoDB',
    sqlite_autoincrement=True,  # un numéro cité ne sert qu'une fois
    )
    with op.batch_alter_table('sensitive', schema=None) as batch_op:
        batch_op.create_index('ix_sensitive_machine', ['machine'], unique=False)

    op.create_table('sessions',
    sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), nullable=False),
    sa.Column('machine', sa.BigInteger(), nullable=False),
    sa.Column('who', sa.String(length=400), nullable=False),
    sa.Column('person', sa.String(length=400), nullable=False),
    sa.Column('account', sa.BigInteger(), nullable=False),
    sa.Column('user', sa.Text().with_variant(mysql.LONGTEXT(), 'mariadb').with_variant(mysql.LONGTEXT(), 'mysql'), nullable=False),
    sa.Column('route', sa.String(length=80), nullable=False),
    sa.Column('origin', sa.String(length=24), nullable=False),
    sa.Column('via_session', sa.BigInteger(), nullable=False),
    sa.Column('started', sa.BigInteger(), nullable=False),
    sa.Column('ended', sa.BigInteger(), nullable=False),
    sa.Column('exits', sa.Text().with_variant(mysql.LONGTEXT(), 'mariadb').with_variant(mysql.LONGTEXT(), 'mysql'), nullable=False),
    sa.Column('recording', sa.String(length=200), nullable=False),
    sa.Column('closed_by', sa.String(length=400), nullable=False),
    sa.Column('reason', sa.Text().with_variant(mysql.LONGTEXT(), 'mariadb').with_variant(mysql.LONGTEXT(), 'mysql'), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_sessions')),
    mariadb_charset='utf8mb4',
    mariadb_collate='utf8mb4_nopad_bin',
    mariadb_engine='InnoDB',
    sqlite_autoincrement=True,  # un numéro cité ne sert qu'une fois
    )
    with op.batch_alter_table('sessions', schema=None) as batch_op:
        batch_op.create_index('ix_sessions_machine_started', ['machine', 'started'], unique=False)
        batch_op.create_index('ix_sessions_person_started', ['person', 'started'], unique=False)
        batch_op.create_index('ix_sessions_started', ['started'], unique=False)
        batch_op.create_index('ix_sessions_who_started', ['who', 'started'], unique=False)

    op.create_table('shares',
    sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), nullable=False),
    sa.Column('machine', sa.BigInteger(), nullable=False),
    sa.Column('owner', sa.String(length=400), nullable=False),
    sa.Column('person', sa.String(length=400), nullable=False),
    sa.Column('level', sa.String(length=24), nullable=False),
    sa.Column('account', sa.BigInteger(), nullable=False),
    sa.Column('created', sa.BigInteger(), nullable=False),
    sa.Column('actor', sa.String(length=400), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_shares')),
    sa.UniqueConstraint('machine', 'person', name='uq_shares_machine_person'),
    mariadb_charset='utf8mb4',
    mariadb_collate='utf8mb4_nopad_bin',
    mariadb_engine='InnoDB',
    sqlite_autoincrement=True,  # un numéro cité ne sert qu'une fois
    )
    with op.batch_alter_table('shares', schema=None) as batch_op:
        batch_op.create_index('ix_shares_person', ['person'], unique=False)



def downgrade() -> None:
    with op.batch_alter_table('shares', schema=None) as batch_op:
        batch_op.drop_index('ix_shares_person')

    op.drop_table('shares')
    with op.batch_alter_table('sessions', schema=None) as batch_op:
        batch_op.drop_index('ix_sessions_who_started')
        batch_op.drop_index('ix_sessions_started')
        batch_op.drop_index('ix_sessions_person_started')
        batch_op.drop_index('ix_sessions_machine_started')

    op.drop_table('sessions')
    with op.batch_alter_table('sensitive', schema=None) as batch_op:
        batch_op.drop_index('ix_sensitive_machine')

    op.drop_table('sensitive')
    with op.batch_alter_table('procedures', schema=None) as batch_op:
        batch_op.drop_index('ix_procedures_machine')

    op.drop_table('procedures')
    op.drop_table('machines')
    op.drop_table('host_keys')
    with op.batch_alter_table('commands', schema=None) as batch_op:
        batch_op.drop_index('ix_commands_who_at')
        batch_op.drop_index('ix_commands_session')
        batch_op.drop_index('ix_commands_machine_at')

    op.drop_table('commands')
    with op.batch_alter_table('accounts', schema=None) as batch_op:
        batch_op.drop_index('ix_accounts_entry')

    op.drop_table('accounts')
