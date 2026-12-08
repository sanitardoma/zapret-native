"""Пользовательские списки zapret: добавление домена (порт ZapretLists.AddDomain)."""
from __future__ import annotations

import re
from pathlib import Path

DOMAIN_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}$", re.IGNORECASE)


def normalize(domain: str) -> str:
    value = domain.strip().lower()
    value = value.removeprefix("*.")
    if value.startswith(("http://", "https://")):
        value = value.split("://", 1)[1].split("/", 1)[0]
    return value.strip(".")


def is_valid(domain: str) -> bool:
    return bool(DOMAIN_RE.match(normalize(domain)))


def add_domain(zapret_dir: str, domain: str, exclude: bool = False) -> tuple[bool, str]:
    value = normalize(domain)
    if not is_valid(value):
        return False, f"некорректный домен: {domain}"
    lists = Path(zapret_dir) / "lists"
    if not lists.is_dir():
        return False, f"нет папки lists: {lists}"
    target = lists / ("list-exclude-user.txt" if exclude else "list-user.txt")
    existing = set()
    if target.is_file():
        existing = {line.strip().lower() for line in target.read_text(encoding="utf-8", errors="replace").splitlines()}
    if value in existing:
        return True, f"уже в {target.name}"
    try:
        with target.open("a", encoding="utf-8", newline="") as stream:
            stream.write(value + "\n")
    except OSError as error:
        return False, str(error)
    return True, str(target)
