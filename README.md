# Запрет — обход блокировок DPI для Windows

[![build](https://github.com/sanitardoma/zapret-native/actions/workflows/build.yml/badge.svg)](../../actions)
[![python version](https://img.shields.io/badge/python-4.8.0-2ea043)](../../releases)
[![python](https://img.shields.io/badge/python-4.8.0%20web--UI-3776ab)](python/)
[![platform](https://img.shields.io/badge/c%23-WPF-555)](native/)
[![platform](https://img.shields.io/badge/platform-Windows%2010%2F11%20x64-0078d4)](#требования)
[![license](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

Обход блокировок DPI на Windows: [zapret](https://github.com/Flowseal/zapret-discord-youtube)
(winws2), VPN: встроенный **Xray**, **INCY** и любой локальный SOCKS5/HTTP-клиент (v2rayN,
NekoRay, Clash/Mihomo, sing-box, Hiddify, Shadowsocks, Outline), полный
**TUN-режим** (tun2socks + wintun), Telegram-мост [tg-ws-proxy](https://github.com/Flowseal/tg-ws-proxy)
и список заблокированных доменов **Re:filter** (~81 тыс.). Есть менеджер компонентов:
программа сама проверяет версии и обновляет zapret, Xray, tg-ws-proxy, tun2socks и список.

Интерфейс web-UI повторяет [bypass-tray](https://github.com/Blazeeers/bypass-tray)
(CSS и разметка, MIT): схема путей со скоростями по каждому маршруту, чипы сценариев,
профили сервисов, аккордеоны настроек.

- **[`python/`](python/)** — **основная версия 4.8.0**: web-UI (pywebview) и tkinter-GUI;
- **[`native/`](native/)** — C#/WPF-версия 4.7.2 (вторичная; в релизе 4.8.0 не менялась по указанию).

Все релизы нумеруются единым `vX.Y.Z` и содержат `ZapretPython.exe` и
`ZapretNative-X.Y.Z.zip`. Всё работает локально: без аккаунтов, облака и телеметрии.

![Главная](screenshots/home.png)

**Документация (GitHub Pages):** https://sanitardoma.github.io/zapret-native/

## Зачем это

- **YouTube и Discord перестали открываться** — включите обход DPI: программа сама
  подберёт пресет под вашего провайдера и проверит результат.
- **Нужен Discord-голос** — есть отдельные проверки UDP/STUN и пресеты с фильтром UDP.
- **Telegram грузится** — встроен мост `tg-ws-proxy`: скачивание, запуск, ссылка `tg://`
  и открытие в Telegram в один клик.
- **Игры с античитом** — пауза обхода на время античита, VPN-режим только для нужного.
- **Сайт блокируют целиком** — VPN: Xray, INCY или свой клиент (импорт `vless://`, `vmess://`,
  `trojan://`, `ss://` и подписок), локальный SOCKS5; для игр с античитом — TUN-режим.
- **Нужен список заблокированных сайтов** — Re:filter (~81 тыс. доменов) скачивается
  и обновляется из программы, маршрут по списку виден на схеме.
- **Разобраться, что именно блокирует** — «Диагноз DPI» объясняет причину (RST, таймаут,
  DNS, UDP) и подсказывает стратегию, вместо слепого перебора.

## Возможности

**Обход DPI**
- Автоподбор пресета: каждый кандидат прогоняется 1–3 раза, считается медиана и
  стабильность — «моргающий» пресет не выигрывает случайно.
- Отпечаток сети (OUI шлюза + подсеть + DNS + MTU): пресет привязывается к сети, а не
  к её имени; переименование Wi-Fi не сбрасывает выбор.
- Пресет по времени суток: запомнить выбор для часа и переключать автоматически.
- Откат при плохом пресете, пауза на античит, сторож winws2, сторож скорости.
- Прямой запуск `winws2` (разбор `.bat`) или через `.bat`; дополнительне аргументы.
- Контроль ipset (полный список / заглушка) и восстановление из `.backup`.
- Блокировка QUIC для браузеров и Discord (иначе голос и видео уходят мимо обхода).

**Сеть и диагностика**
- Диагноз DPI: RST / таймаут / DNS / UDP с рекомендацией пресетов.
- Здоровье соединения 0–100 из доступности, скорости, пинга и стабильности.
- Проверки YouTube, Discord, Google, Telegram, голоса (STUN), QUIC и задержки.
- Конфликты (чужой winws, GoodbyeDPI, SpoofDPI, Proxifier), MTU-проба, IPv6, DoH.
- Чёрный ящик: кольцевой буфер журнала + состояние, дамп при сбое и по кнопке.
- Отчёт «плохо работает»: один файл для разбора — здоровье, диагноз, журнал, конфиг
  без секретов.

**VPN, Telegram, телефон**
- VPN: автоопределение запущенного локального прокси (v2rayN, NekoRay, Clash/Mihomo,
  sing-box, Hiddify, Shadowsocks, Outline), режимы Xray и INCY, порт SOCKS5,
  диагностика маршрута Discord, TUN через выбранный прокси.
- Telegram: скачивание `tg-ws-proxy` (с проверкой SHA-256), запуск, перехват ссылки
  `tg://` из конфига прокси, открытие в Telegram, сторож и перезапуск.
- LAN-прокси для телефона: обязательный пароль (DPAPI), по умолчанию только localhost,
  доступ из сети — отдельным переключателем.

**Надёжность и удобство**
- Машина времени настроек: снимки `config.json`, отличия и возврат в один клик.
- Автообновление программы по манифесту с проверкой SHA-256 и откатом на предыдущий exe.
- Обновление zapret с GitHub и переносом пользовательских списков.
- Автозапуск при входе/загрузке, сторожевая задача, горячие клавиши, командная палитра
  `Ctrl+K`, русский и частично английский интерфейс, тёмная/светлая тема,
  **менеджер компонентов** (версии и обновления zapret, Xray, tg-ws-proxy, tun2socks,
  списка Re:filter), **список заблокированных доменов Re:filter** (~81 тыс.),
  **TUN-режим** (tun2socks + wintun, нужны права администратора), скорости по путям
  в КБ/с на схеме.

### Автообновление

В **Настройки → Автообновление** укажите URL манифеста:

```
https://raw.githubusercontent.com/sanitardoma/zapret-native/main/update-manifest.json
```

Кнопка «Проверить» скачает ZIP релиза, сверит SHA-256 и установит его с откатом
на предыдущую версию, если новая не запустится. Формат манифеста — `update-manifest.json`
в корне репозитория.
## Две версии

- **[`python/`](python/)** — **основная версия 4.8.0**: полный набор функций, web-UI и tkinter-GUI;
  релиз `v4.8.0` содержит обновлённый `ZapretPython.exe`; C#-артефакт остаётся от 4.7.2.
- **[`native/`](native/)** — C#/WPF-версия (вторичная): те же функции, поддерживается по мере переноса из Python.
  Подробности — [python/README.md](python/README.md).

## Скриншоты

| Профили сервисов | VPN и Telegram | Диагностика |
|---|---|---|
| ![Профили](screenshots/profiles.png) | ![VPN](screenshots/vpn.png) | ![Диагностика](screenshots/diagnostics.png) |

| Настройки и компоненты | Команды `Ctrl+K` |
|---|---|
| ![Настройки](screenshots/settings.png) | ![Палитра](screenshots/palette.png) |

## Требования

- Windows 10/11 x64, .NET Framework 4.8 (есть в системе).
- Права администратора — для запуска `winws2`/WinDivert (UAC запрашивается при старте).
- [zapret 2.0.0+](https://github.com/Flowseal/zapret-discord-youtube) — папка с
  `winws2.exe`, `lua`, `lists` (путь выбирается в мастере первого запуска).
- Опционально: сторонний VPN-клиент (любой локальный SOCKS5/HTTP) и `tg-ws-proxy`
  для Telegram — мост программа умеет скачать сама.

## Быстрый старт (Python — основная версия)

1. Скачайте `ZapretPython.exe` из [последнего python-релиза](../../releases)
   (`v4.8.0`).
2. Запустите **от имени администратора** (нужен драйвер WinDivert).
3. Мастер первого запуска: укажите папку zapret (или «Скачать zapret») → проверьте драйвер →
   «Готово».
4. На Главной нажмите **«Подобрать и включить»** — программа переберёт пресеты,
   проверит цели и включит лучший.
5. Для Telegram: **VPN → Telegram → «Скачать tg-ws-proxy» → «Включить мост» →
   «Открыть в Telegram»**.

C#-версия (вторичная) запускается так же: `ZapretNative-4.7.2.zip` → `ZapretNative.exe`
(UAC → «Да»), шаги мастера те же.

## Сборка из исходников

```powershell
# из корня репозитория, Windows PowerShell 5.1
powershell -ExecutionPolicy Bypass -File .\native\Build-Native.ps1
# результат: native\bin\ZapretNative.exe
```

Скрипт использует системный `csc.exe` (.NET Framework 4.8) и ссылки WPF; внешние
пакеты не нужны. Подробнее — [docs/BUILD.md](docs/BUILD.md).

Тесты:

```powershell
powershell -ExecutionPolicy Bypass -File .\native\ci\build-and-test.ps1
```

## Конфигурация

C#-версия: `native\bin\config.json` (схема v4), данные — `native\bin\data\`.
Python-версия: `%LOCALAPPDATA%\ZapretPy\config.json`, журнал рядом.
Секреты (пароль LAN-прокси) хранятся в DPAPI, открытый текст удаляется миграцией.
Описание полей и каталогов — [docs/CONFIG.md](docs/CONFIG.md). Историю настроек можно
посмотреть и откатить в **Настройки → История настроек**.

## Безопасность

- Пароль LAN-прокси обязателен, сравнение постоянное по времени, по умолчанию прокси
  слушает только `127.0.0.1`.
- Пути к zapret/INCY/tg-прокси проверяются на недопустимые символы перед запуском.
- Загрузки проверяются по размеру и PE-заголовку, `tg-ws-proxy` — по SHA-256 с GitHub.
- Отчёты вырезают секреты из конфига; телеметрии нет.
- Подробно — [SECURITY.md](SECURITY.md).

## Архитектура

| Модуль | Назначение |
|---|---|
| `Engine.cs` | состояние приложения, сценарии, тики, откат, здоровье |
| `ZapretEngine.cs` | запуск/остановка `winws2`, драйвер, вывод |
| `Scanner.cs` | автоподбор пресетов, стабильность, медиана |
| `Diagnosis.cs` | диагноз DPI и рекомендации |
| `ZapretLists.cs` | списки доменов, ipset, QUIC, Discord |
| `Telegram.cs` | мост `tg-ws-proxy`, ссылка, сторож |
| `Platform.cs` | сеть, IPv6, DoH, MTU, LAN-прокси, горячие клавиши |
| `ConfigStore.cs` / `ConfigHistory.cs` | конфиг, миграции, снимки |
| `UpdateGuard.cs` / `AppUpdater.cs` | откат версии, автообновление |
| `BlackBox.cs` / `HashUtil.cs` | дампы, SHA-256 |
| `Screens.cs` / `Ui.cs` / `Theme.cs` | интерфейс (WPF, code-only) |

Подробнее — [ARCHITECTURE.md](ARCHITECTURE.md).

## Ограничения

- Это **не VPN-сервис**: нет серверов, аккаунтов и подписок; обход работает на вашем
  устройстве и зависит от провайдера.
- Обход DPI не гарантирует доступ ко всему: часть блокировок делается на уровне
  IP/ASN, тогда нужен VPN (INCY) или другой выходной узел.
- TUN поднимает программа (tun2socks) через выбранный SOCKS5-прокси; у INCY есть и свой TUN.
- Локализация: английский интерфейс покрывает навигацию, заголовки и кнопки; длинные
  подсказки остаются на русском.
- Windows-only, подпись кода отсутствует (SmartScreen может предупредить).

## Подпись и проверка

Сейчас релизы **не подписаны** сертификатом (SmartScreen может предупредить при первом
запуске). Целостность проверяется по SHA-256:

```powershell
Get-FileHash .\ZapretNative-4.7.2.zip -Algorithm SHA256
# сверьте с dist/SHA256SUMS.txt или полем digest в релизе
```

Если у вас есть сертификат подписи кода, подпись можно включить в CI без правки кода:
добавьте секреты `SIGN_PFX_BASE64` (PFX в base64) и `SIGN_PFX_PASSWORD` — workflow
подпишет `ZapretNative.exe` через `native/sign.ps1` (signtool, SHA-256, timestamp).
Локально:

```powershell
.\native\sign.ps1 -Pfx .\cert.pfx -Password <пароль>
.\native\sign.ps1 -Verify
```
## Дисклеймер

Программа управляет сторонними инструментами (zapret, INCY, tg-ws-proxy) и не изменяет
их код. Используйте с учётом законов вашей страны и условий провайдера. Авторы не несут
ответственности за последствия применения.

## Благодарности

- [Blazeeers/bypass-tray](https://github.com/Blazeeers/bypass-tray) — идея интерфейса «всё в
  одном окне» и набор сценариев (профили, трей, автообновление), которые вдохновили этот
  проект. Код не копировался: bypass-tray написан на Python, здесь — C#/WPF.
- [Flowseal/zapret-discord-youtube](https://github.com/Flowseal/zapret-discord-youtube) — zapret и пресеты.
- [Flowseal/tg-ws-proxy](https://github.com/Flowseal/tg-ws-proxy) — локальный MTProto-прокси.
- INCY и сторонние VPN-клиенты — не входят в репозиторий.

## Лицензия

[MIT](LICENSE).
