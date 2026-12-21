"""Aron CLI entry point. Run with: python -m aron.cli"""
from aron.cli import main

if __name__ == "__main__":
    import sys
    sys.exit(main() or 0)
