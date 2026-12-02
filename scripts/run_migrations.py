#!/usr/bin/env python3
"""Run database migrations."""
import asyncio
import sys
import os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from alembic.config import Config
from alembic import command


def run_migrations():
    """Run alembic migrations."""
    alembic_cfg = Config("alembic.ini")
    command.upgrade(alembic_cfg, "head")
    print("✅ Migrations applied successfully!")


if __name__ == "__main__":
    run_migrations()