# Запрет — Python-версия

Полнофункциональный порт нативной C#/WPF-версии «Запрета» на Python: обход DPI через
[zapret](https://github.com/Flowseal/zapret-discord-youtube), проверки, автоподбор,
Telegram-мост, LAN-прокси, автоматизация и два интерфейса — **web (pywebview)** и
**классический tkinter**.

Версия: **0.4.0** · C#-версия 3.13.1 остаётся основной в [`native/`](../native/).

![Web-интерфейс](docs/webui.png)

## Возможности

### Обход DPI
- Прямой запуск `winws2.exe` из `.bat`-пресетов zapret (разбор 24/24 пресетов 2.0.0).
- Автоподбор пресета: прогоны 1–3, медиана, стабильность, счёт, восстановление
  исходного пресета после скана.
- Расписание включения/выключения (два окна), профили сетей (SSID) и часов.
- Античит-пауза, сторож скорости, автозапуск, автоперезапуск.
- QUIC-блок (правила брандмауэра UDP/443 для браузеров и Discord), системный прокси
  WinINET, IPv6 на активном адаптере, перезапуск Discord.

### Диагностика
- Проверки HTTP с TLS 1.2, STUN для голоса, замер скорости.
- Классификация причин: RST / таймаут / DNS / TLS / UDP.
- Диагноз DPI с рекомендациями (split/fake, oob/autottl, udp/discord).
- Здоровье соединения, история настроек с откатом, чёрный ящик, конфликты окружения,
  MTU до 1.1.1.1, версия установленного и актуального zapret.

### Сеть и сервисы
- Telegram-мост `tg-ws-proxy`: скачивание с проверкой SHA-256, запуск, ссылка `tg://`,
  сторож, открытие в Telegram.
- LAN-прокси для телефона: Basic-авторизация, DPAPI-пароль, только localhost по умолчанию.
- INCY VPN: статус, запуск/остановка, порт SOCKS.
- Пользовательские списки доменов (`add-domain`).

### Интерфейсы
- **Web-UI (pywebview):** макет C#-версии — сайдбар, здоровье, схема подключения,
  проверки, сценарии; тёмная тема; frameless-окно.
- **tkinter-GUI:** обзор, подбор, журнал, VPN/Telegram, диагностика, настройки.
- **Трей (pystray)** и **глобальные горячие клавиши** (`Ctrl+Alt+B` — обход,
  `Ctrl+Alt+D` — Discord).
- Мастер первого запуска, локализация RU/EN, portable-режим (`portable.txt`).

![tkinter-GUI](docs/screenshot.png)

## Установка и запуск

Требования: Windows 10/11, Python 3.11+, установленный zapret 2.0.0+.

```powershell
cd python
python -m pip install -e .
python -m pip install pywebview pystray pillow   # web-UI, трей
py -m zapret_py status
py -m zapret_py gui        # tkinter
py -m zapret_py webui      # web (pywebview)
```

Права администратора нужны только для `on`, `scan`, QUIC-блока и IPv6.

Готовый exe: [preview-релиз](https://github.com/sanitardoma/zapret-native/releases/tag/python-v0.3.3)
(сборка 0.3.3; для 0.4.0 — `python\build.ps1 -Exe`).

## Команды CLI

| Команда | Назначение |
|---|---|
| `status`, `presets`, `on`, `off` | состояние и управление обходом |
| `check`, `diagnose`, `scan --enable` | проверки, диагноз, автоподбор |
| `health`, `history`, `report` | здоровье, снимки конфига, чёрный ящик |
| `telegram on/off/link/open` | мост tg-ws-proxy |
| `lan on/off/password` | LAN-прокси |
| `quic on/off/status` | QUIC-блок |
| `proxy on/off/status` | системный прокси |
| `incy on/off/status` | INCY VPN |
| `ipv6 on/off/status`, `discord` | IPv6, перезапуск Discord |
| `conflicts`, `add-domain` | конфликты, списки доменов |
| `mtu`, `zapret-version`, `update` | MTU, версии, обновления |
| `tick`, `autostart`, `import-csharp` | автоматизация, автозапуск, импорт конфига C# |
| `gui`, `webui` | интерфейсы |

## Архитектура

| Модуль | Ответственность |
|---|---|
| `config.py`, `journal.py` | конфиг v4 (импорт C#), журнал |
| `presets.py`, `engine.py` | разбор пресетов, winws2, WinDivert |
| `checks.py`, `scanner.py`, `health.py` | проверки, подбор, здоровье |
| `behaviors.py` | расписание, профили, античит, сторож скорости |
| `telegram.py`, `lanproxy.py`, `incy.py` | мост, LAN-прокси, VPN |
| `quic.py`, `sysproxy.py`, `ipv6.py`, `portable.py` | системные функции |
| `tray.py`, `hotkeys.py`, `wizard.py`, `locale.py` | UI-обвязка |
| `updateguard.py`, `zapret_tools.py` | обновления, MTU, версии |
| `cli.py`, `gui.py`, `webui.py`, `webui/index.html` | интерфейсы |

## Тесты

```powershell
cd python
python -m pytest -q
```

**54 теста**: ядро, стресс (потоки, LAN-прокси, журнал, конфиг), поведение, web-UI,
системные инструменты. Плюс `ruff` без замечаний.

## Отличия от C#-версии

- Визуально: web-UI повторяет макет, tkinter — упрощённый; WPF-анимации не переносились.
- Нет редактирования подписок INCY изнутри приложения.
- Автоустановка обновлений: проверка и `stage_update`, без полной замены exe в один клик.

## Лицензия

MIT. zapret — сторонний проект Flowseal, в репозиторий не входит.
