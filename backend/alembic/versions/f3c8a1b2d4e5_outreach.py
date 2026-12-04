"""agent outreach: university + corporate decision-maker contacts

Revision ID: f3c8a1b2d4e5
Revises: e7a2b9c4d013
"""
from alembic import op
import sqlalchemy as sa

revision = 'f3c8a1b2d4e5'
down_revision = 'e7a2b9c4d013'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'outreach_contacts',
        sa.Column('id', sa.String(32), primary_key=True),
        sa.Column('webinar_id', sa.String(48), sa.ForeignKey('webinars.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('campaign', sa.String(16), nullable=False, index=True),
        sa.Column('country', sa.String(80), index=True),
        sa.Column('org_name', sa.String(200), nullable=False),
        sa.Column('industry', sa.String(120)),
        sa.Column('website', sa.String(300)),
        sa.Column('full_name', sa.String(200), nullable=False),
        sa.Column('first_name', sa.String(80)),
        sa.Column('designation', sa.String(200)),
        sa.Column('email', sa.String(200), nullable=False),
        sa.Column('email_status', sa.String(24)),
        sa.Column('linkedin', sa.String(300)),
        sa.Column('source_url', sa.String(300)),
        sa.Column('data_source', sa.String(48)),
        sa.Column('agent', sa.String(80)),
        sa.Column('batch', sa.Integer, index=True),
        sa.Column('status', sa.String(16), nullable=False, server_default='new', index=True),
        sa.Column('message_id', sa.String(200)),
        sa.Column('queued_at', sa.DateTime(timezone=True)),
        sa.Column('sent_at', sa.DateTime(timezone=True)),
        sa.Column('bounced_at', sa.DateTime(timezone=True)),
        sa.Column('replied_at', sa.DateTime(timezone=True)),
        sa.Column('unsubscribed_at', sa.DateTime(timezone=True)),
        sa.Column('followup_needed', sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column('followup_note', sa.Text),
        sa.Column('reply_snippet', sa.Text),
        sa.Column('notes', sa.Text),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint('email', name='uq_outreach_email'),
    )


def downgrade():
    op.drop_table('outreach_contacts')
