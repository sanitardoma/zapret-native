# Запрет — Python-версия

Основная версия «Запрета» на Python: обход DPI через
[zapret](https://github.com/Flowseal/zapret-discord-youtube), VPN INCY и Xray,
TUN-режим (tun2socks + wintun), Telegram-мост, список Re:filter, менеджер компонентов,
проверки и автоподбор. Два интерфейса — **web (pywebview)** в стиле
[bypass-tray](https://github.com/Blazeeers/bypass-tray) (CSS и разметка, MIT)
и **классический tkinter**.

Версия: **4.9.1** · Python — основная версия; C# 4.7.2 в [`native/`](../native/) вторичная (в этом релизе не менялась).
Правила переноса правок — в [PARITY.md](PARITY.md): сначала Python, потом C#.

На Главной — схема маршрутов и карточка **«Маршруты и препятствия»**: для каждого
пути видно скорость ↓/↑, пинг, причину ошибки/препятствия, совет и кнопку действия;
встроенные справки объясняют схему, оценку здоровья, автоподбор и проверки.

![Web-интерфейс](docs/webui.png)

## Web-интерфейс в стиле bypass-tray

С 4.4.0 web-UI собран на CSS и разметке проекта
[Blazeeers/bypass-tray](https://github.com/Blazeeers/bypass-tray) (MIT, атрибуция —
`../THIRD_PARTY.md`):

- сайдбар 232 px с точкой-брендом, шапка с заголовком и кнопками темы/выхода;
- токены и компоненты образца: `.card`, `.chip(s)`, `.button`, `.badge`, `.accordion`,
  `.field`, `.switch`, `.map-*`, `.profile-card`, `.diag-item`, `.journal-item`;
- **схема подключения** WAN → Прямой путь / Обход DPI / VPN / tg-ws-proxy / TUN:
  чипы на линиях, адресаты с кнопками «Проверить», SVG-линии по алгоритму образца,
  скорости по каждому пути в КБ/с;
- **шесть экранов**: Главная (схема, здоровье, проверки, подбор, скорость),
  Профили (19 карточек), VPN (INCY, Xray, Telegram), Диагностика (карточки состояния),
  Журнал (фильтры, поиск), Настройки (аккордеоны + «Компоненты»);
- **мастер первого запуска** и **командная палитра Ctrl+K** — оверлеи в тех же компонентах.

C#/WPF-версия сохраняет прежний WPF-интерфейс; структура Python-кода по-прежнему
соотносится с C# по таблице ниже (экраны и `Ui`):

| C# (`native/src/`) | Python |
|---|---|
| `Theme.cs` | `webui/app.css` + палитра в `webui_kit.py` |
| `Ui.cs` | `zapret_py/webui_kit.py` |
| `MainWindow.cs` | `zapret_py/webui_shell.py` |
| `Screens.cs` | `webui_screens.py`, `webui_profiles.py`, `webui_diag.py`, `webui_settings.py` |
| `WizardWindow.cs`, `PaletteWindow.cs` | `webui_dialogs.py` |
| `Engine.cs` (`App`) | `zapret_py/webui.py` (`UiState`, `Api`) |

## Возможности

### Обход DPI
- Прямой запуск `winws2.exe` из `.bat`-пресетов zapret (разбор 24/24 пресетов 2.0.0).
- Автоподбор пресета: прогоны 1–3, медиана, стабильность, счёт, восстановление
  исходного пресета после скана; шаг и прогресс видны на Главной.
- Расписание включения/выключения (два окна), профили сетей (SSID) и часов.
- Античит-пауза, сторож скорости, автозапуск, автоперезапуск.
- QUIC-блок (UDP/443 для браузеров и Discord), системный прокси WinINET,
  IPv6 на активном адаптере, перезапуск Discord, сценарии (игры, стримы, максимум).

### Диагностика
- Проверки HTTP с TLS 1.2, STUN для голоса, замер скорости.
- Классификация причин: RST / таймаут / DNS / TLS / UDP.
- Диагноз DPI с рекомендациями, здоровье 0–100, история настроек с откатом,
  чёрный ящик, конфликты окружения, MTU, версии zapret.
- DoH (`netsh dns`), ipset (проверка и восстановление из `.backup`), режим TUN из
  конфига INCY, обновление zapret с GitHub из окна, горячие клавиши `Ctrl+Alt+Z/V/D`.
- Отпечаток сети (OUI шлюза + подсеть + DNS + MTU) и пресет под сеть, автоматизация
  `Watch` (расписание, сети, часы, античит, сторож скорости), сторожевой перезапуск.

### Сеть и сервисы
- Telegram-мост `tg-ws-proxy`: скачивание с проверкой SHA-256, запуск, ссылка `tg://`,
  сторож, открытие в Telegram.
- LAN-прокси для телефона: Basic-авторизация, DPAPI-пароль, только localhost по умолчанию.
- INCY VPN: статус, запуск/остановка, порт SOCKS.
- Пользовательские списки доменов (`add-domain`).

### Интерфейсы
- **Web-UI (pywebview):** полный аналог C#-окна, тёмная и светлая темы, frameless.
- **tkinter-GUI:** обзор, подбор, журнал, VPN/Telegram, диагностика, настройки.
- **Трей (pystray)**: меню как в C# и уведомления; глобальные горячие клавиши.
- Обновление программы «в один клик» по манифесту (скачивание, SHA-256, замена, перезапуск).
- Portable-режим (`portable.txt`), язык RU/EN, автозапуск через планировщик задач.
- Старт свёрнутым, включение обхода при старте, остановка при выходе и откат пресета
  после переключения — как в C#.
- Кнопка «Выход» в шапке отключает обход, VPN и мост и закрывает программу вместе с треем;
  крестик по-прежнему прячет окно в трей, как в C#.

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

Готовый exe: [релиз v4.9.1](https://github.com/sanitardoma/zapret-native/releases/tag/v4.9.1)
(`ZapretPython.exe` + `SHA256SUMS-python.txt`; сборка — `python\build.ps1 -Exe`).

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
| `config.py`, `journal.py` | конфиг v4 (поля как в C#), журнал с очисткой |
| `presets.py`, `engine.py` | разбор пресетов, winws2, WinDivert |
| `checks.py`, `scanner.py`, `health.py` | проверки, подбор, здоровье, снимки конфига |
| `behaviors.py` | расписание, профили, античит, сторож скорости |
| `telegram.py`, `lanproxy.py`, `incy.py` | мост, LAN-прокси, VPN |
| `quic.py`, `sysproxy.py`, `ipv6.py`, `portable.py` | системные функции |
| `tray.py`, `hotkeys.py`, `wizard.py`, `locale.py` | UI-обвязка |
| `updateguard.py`, `zapret_tools.py` | обновления, MTU, версии |
| `webui_kit.py`, `webui_shell.py`, `webui_screens.py` | web-UI: элементы, окно, экраны |
| `webui_profiles.py`, `webui_diag.py`, `webui_settings.py`, `webui_dialogs.py` | web-UI: экраны и оверлеи |
| `webui.py`, `webui/index.html`, `webui/app.css`, `webui/app.js` | web-UI: окно, мост, стили, рантайм |
| `cli.py`, `gui.py` | CLI и tkinter |

Демо-рендер для сверки с C# (без запуска окна):

```powershell
py -m zapret_py.webui --demo --screen settings --out settings.html
py -m zapret_py.webui --demo --overlay palette --out palette.html
```

## Тесты

```powershell
cd python
python -m pytest -q --basetemp=.tmp\pt
python -m ruff check zapret_py tests webui
```

**155 тестов**: ядро, стресс (потоки, LAN-прокси, журнал, конфиг), поведение, web-UI
(шесть экранов, действия, палитра, мастер), системные инструменты (MTU, версии, DoH,
ipset, распаковка и перенос списков при обновлении zapret), скрытый запуск процессов
(без окон консоли и без `tasklist`). Плюс `ruff` без замечаний.

## Отличия от C#-версии

- Мастер и палитра — оверлеи внутри окна (в C# это отдельные окна); размеры и тексты те же.
- Шрифтовые метрики WebView2 отличаются от WPF на ±1–2 px.
- Обновление zapret подтверждается через `confirm()` (в C# — `MessageBox`).
- Оставшиеся отличия перечислены в [PARITY.md](PARITY.md#5-функциональные-пробелы-python-версии):
  замена exe «в один клик», уведомления трея, отпечаток сети, переключение TUN INCY.

## Лицензия

MIT. zapret — сторонний проект Flowseal, в репозиторий не входит.
