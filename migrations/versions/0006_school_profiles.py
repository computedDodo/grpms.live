"""Reversible school archiving, profile requests and explicit absences."""

import sqlalchemy as sa
from alembic import op

revision = '0006_school_profiles'
down_revision = '0005_grpms_v2'


def upgrade():
    op.add_column('schools', sa.Column('archived_at', sa.DateTime()))
    op.add_column('students', sa.Column('guardian_name', sa.String(120)))
    op.add_column('students', sa.Column('guardian_phone', sa.String(32)))
    op.add_column('students', sa.Column('profile_fields', sa.JSON()))
    for name in ('absence_mask', 'required_mask'):
        op.add_column('score_entry_status', sa.Column(name, sa.Integer()))
    op.create_table(
        'profile_requests',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('school_id', sa.Integer(), sa.ForeignKey('schools.id'), nullable=False),
        sa.Column('student_id', sa.Integer(), sa.ForeignKey('students.id'), nullable=False),
        sa.Column('requester_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('reviewer_id', sa.Integer(), sa.ForeignKey('users.id')),
        sa.Column('before', sa.JSON(), nullable=False),
        sa.Column('proposed', sa.JSON(), nullable=False),
        sa.Column('state', sa.String(16), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('reviewed_at', sa.DateTime()),
    )
    op.create_index('ix_profile_review', 'profile_requests', ['school_id', 'state', 'student_id'])


def downgrade():
    op.drop_table('profile_requests')
    for field in ('absence_mask', 'required_mask'):
        op.drop_column('score_entry_status', field)
    for field in ('guardian_name', 'guardian_phone', 'profile_fields'):
        op.drop_column('students', field)
    op.drop_column('schools', 'archived_at')
