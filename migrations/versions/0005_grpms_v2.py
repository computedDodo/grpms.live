"""Nullable admission boundaries and per-score submission evidence. No backfill."""

from alembic import op
import sqlalchemy as sa

revision = '0005_grpms_v2'
down_revision = '0004_enforce_school_code_uniqueness'


def upgrade():
    with op.batch_alter_table('students') as batch:
        for field, table in [
            ('admission_session_id', 'academic_sessions'),
            ('admission_term_id', 'terms'),
        ]:
            batch.add_column(sa.Column(field, sa.Integer(), nullable=True))
            batch.create_foreign_key('fk_students_' + field, table, [field], ['id'])
            batch.create_index('ix_students_' + field, [field])
    op.create_table(
        'score_entry_status',
        sa.Column(
            'score_id',
            sa.Integer(),
            sa.ForeignKey('scores.id', ondelete='CASCADE'),
            primary_key=True,
        ),
        sa.Column('allocation_id', sa.Integer(), nullable=False),
        sa.Column('teacher_id', sa.Integer(), nullable=False),
        sa.Column('submitted_by', sa.Integer(), nullable=False),
        sa.Column('component_mask', sa.Integer(), nullable=False),
        sa.Column('submitted_at', sa.DateTime(), nullable=False),
    )


def downgrade():
    op.drop_table('score_entry_status')
    with op.batch_alter_table('students') as batch:
        for field in ('admission_session_id', 'admission_term_id'):
            batch.drop_constraint('fk_students_' + field, type_='foreignkey')
            batch.drop_index('ix_students_' + field)
            batch.drop_column(field)
