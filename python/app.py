"""Точка входа для PyInstaller: без аргументов открывает web-UI, с аргументами — CLI."""
import sys

from zapret_py.cli import main

if len(sys.argv) == 1:
    # Основной интерфейс — web-UI, повторяющий окно C#-версии; tkinter доступен как `gui`.
    sys.argv.append("webui")

if __name__ == "__main__":
    sys.exit(main())