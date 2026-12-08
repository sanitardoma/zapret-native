"""Точка входа для PyInstaller: без аргументов открывает GUI, с аргументами — CLI."""
import sys

from zapret_py.cli import main

if len(sys.argv) == 1:
    sys.argv.append("gui")

if __name__ == "__main__":
    sys.exit(main())