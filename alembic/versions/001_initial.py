"""Initial migration: create all tables

Revision ID: 001
Revises: 
Create Date: 2024-01-01 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Users table
    op.create_table(
        'users',
        sa.Column('id', sa.BigInteger(), nullable=False),
        sa.Column('username', sa.String(length=255), nullable=True),
        sa.Column('first_name', sa.String(length=255), nullable=True),
        sa.Column('last_name', sa.String(length=255), nullable=True),
        sa.Column('language_code', sa.String(length=10), nullable=True),
        sa.Column('is_premium', sa.Boolean(), nullable=False, server_default='0'),
        sa.Column('is_bot', sa.Boolean(), nullable=False, server_default='0'),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('last_activity', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('request_count_total', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('cache_hits', sa.Integer(), nullable=False, server_default='0'),
        sa.PrimaryKeyConstraint('id')
    )

    # Audio cache table
    op.create_table(
        'audio_cache',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('url_hash', sa.String(length=64), nullable=False),
        sa.Column('platform', sa.String(length=32), nullable=False),
        sa.Column('original_url', sa.Text(), nullable=False),
        sa.Column('file_id', sa.String(length=255), nullable=False),
        sa.Column('file_unique_id', sa.String(length=255), nullable=True),
        sa.Column('file_size', sa.Integer(), nullable=False),
        sa.Column('duration', sa.Integer(), nullable=True),
        sa.Column('title', sa.String(length=512), nullable=True),
        sa.Column('performer', sa.String(length=255), nullable=True),
        sa.Column('mime_type', sa.String(length=64), nullable=False, server_default='audio/mpeg'),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('expires_at', sa.DateTime(), nullable=True),
        sa.Column('hits', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('last_accessed', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('url_hash')
    )
    op.create_index('ix_audio_cache_platform', 'audio_cache', ['platform'], unique=False)
    op.create_index('ix_audio_cache_created_at', 'audio_cache', ['created_at'], unique=False)

    # Sticker cache table
    op.create_table(
        'sticker_cache',
        sa.Column('file_unique_id', sa.String(length=64), nullable=False),
        sa.Column('file_id', sa.String(length=255), nullable=False),
        sa.Column('is_animated', sa.Boolean(), nullable=False, server_default='0'),
        sa.Column('is_video', sa.Boolean(), nullable=False, server_default='0'),
        sa.Column('width', sa.Integer(), nullable=True),
        sa.Column('height', sa.Integer(), nullable=True),
        sa.Column('file_size', sa.Integer(), nullable=False),
        sa.Column('mime_type', sa.String(length=64), nullable=False),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('expires_at', sa.DateTime(), nullable=True),
        sa.Column('hits', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('last_accessed', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.PrimaryKeyConstraint('file_unique_id')
    )
    op.create_index('ix_sticker_cache_created_at', 'sticker_cache', ['created_at'], unique=False)

    # Rate limits table
    op.create_table(
        'rate_limits',
        sa.Column('user_id', sa.BigInteger(), nullable=False),
        sa.Column('minute_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('minute_window_start', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('hour_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('hour_window_start', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('day_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('day_window_start', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('is_blocked', sa.Boolean(), nullable=False, server_default='0'),
        sa.Column('blocked_until', sa.DateTime(), nullable=True),
        sa.Column('block_reason', sa.String(length=255), nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.PrimaryKeyConstraint('user_id')
    )
    op.create_index('ix_rate_limits_window_start', 'rate_limits', ['minute_window_start'], unique=False)

    # Bot logs table
    op.create_table(
        'bot_logs',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('user_id', sa.BigInteger(), nullable=True),
        sa.Column('username', sa.String(length=255), nullable=True),
        sa.Column('level', sa.String(length=16), nullable=False),
        sa.Column('event_type', sa.String(length=64), nullable=False),
        sa.Column('message', sa.Text(), nullable=False),
        sa.Column('metadata', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_bot_logs_user_id', 'bot_logs', ['user_id'], unique=False)
    op.create_index('ix_bot_logs_level', 'bot_logs', ['level'], unique=False)
    op.create_index('ix_bot_logs_created_at', 'bot_logs', ['created_at'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_bot_logs_created_at', table_name='bot_logs')
    op.drop_index('ix_bot_logs_level', table_name='bot_logs')
    op.drop_index('ix_bot_logs_user_id', table_name='bot_logs')
    op.drop_table('bot_logs')

    op.drop_index('ix_rate_limits_window_start', table_name='rate_limits')
    op.drop_table('rate_limits')

    op.drop_index('ix_sticker_cache_created_at', table_name='sticker_cache')
    op.drop_table('sticker_cache')

    op.drop_index('ix_audio_cache_created_at', table_name='audio_cache')
    op.drop_index('ix_audio_cache_platform', table_name='audio_cache')
    op.drop_table('audio_cache')

    op.drop_table('users')