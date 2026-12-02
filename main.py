#!/usr/bin/env python3
"""Entry point for ZvukiBot."""
from bot.main import main

if __name__ == "__main__":
    import asyncio
    asyncio.run(main())