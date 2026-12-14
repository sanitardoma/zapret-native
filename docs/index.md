# Запрет — обход блокировок DPI для Windows

Две реализации с одинаковым набором функций:

- **Python 4.9.0 — основная** (`python/`): web-UI (pywebview) и tkinter-GUI;
- **C#/WPF 4.7.2 — вторичная** (`native/`).

Внутри — обход DPI на базе [zapret](https://github.com/Flowseal/zapret-discord-youtube)
(winws2), VPN-клиенты INCY и Xray (VLESS / VMess / Trojan / SS), полный TUN-режим
(tun2socks + wintun), Telegram-мост [tg-ws-proxy](https://github.com/Flowseal/tg-ws-proxy),
список заблокированных доменов Re:filter (~81 тыс.) и менеджер компонентов.
Интерфейс web-UI повторяет [bypass-tray](https://github.com/Blazeeers/bypass-tray) (MIT).
Всё локально: без аккаунтов, облака и телеметрии.

![Главная](assets/home.png)

## Возможности

- **Автоподбор пресета** с прогонами и стабильностью, привязка к отпечатку сети,
  пресеты по времени суток.
- **Диагноз DPI** (RST / таймаут / DNS / UDP) с рекомендацией стратегий.
- **Здоровье соединения 0–100** из доступности, скорости, пинга и стабильности.
- **Telegram** через `tg-ws-proxy`: скачивание с проверкой SHA-256, запуск, ссылка
  `tg://`, открытие в Telegram, сторож.
- **VPN INCY и Xray**: импорт `vless://`, `vmess://`, `trojan://`, `ss://` и подписок,
  выбор сервера, локальный SOCKS5, сплит по списку Re:filter.
- **TUN-режим** (tun2socks + wintun): полный туннель, /32 анти-петля для сервера,
  нужны права администратора (обход DPI на это время останавливается).
- **Менеджер компонентов**: версии и обновления zapret, Xray, tg-ws-proxy, tun2socks
  и списка Re:filter — одним нажатием.
- **Скорости по путям** (КБ/с) прямо на схеме: VPN — из статистики Xray, обход —
  из счётчиков процесса winws, «напрямую» — оценка по интерфейсам.
- **LAN-прокси** для телефона с обязательным паролем.
- **Надёжность**: снимки настроек с откатом, чёрный ящик, отчёт «плохо работает»,
  защита от плохого обновления, автообновление по манифесту.
- **UX**: трей, горячие клавиши, командная палитра `Ctrl+K`, расписание, тёмная/светлая тема.

## Быстрый старт

1. Скачайте `ZapretPython.exe` из [Releases](https://github.com/sanitardoma/zapret-native/releases)
   (основная версия) или `ZapretNative-4.7.2.zip` (C#-версия).
2. Запустите от имени администратора (нужен драйвер WinDivert).
3. В мастере укажите папку zapret.
4. На Главной нажмите **«Подобрать и включить»**.

## Документация

- [Сборка](BUILD.md) · [Конфигурация](CONFIG.md) · [Скриншоты](SCREENSHOTS.md)
- [Архитектура](https://github.com/sanitardoma/zapret-native/blob/main/ARCHITECTURE.md) · [Безопасность](https://github.com/sanitardoma/zapret-native/blob/main/SECURITY.md) · [README](https://github.com/sanitardoma/zapret-native#readme)

## Благодарности

- [Blazeeers/bypass-tray](https://github.com/Blazeeers/bypass-tray) — идея интерфейса
  «всё в одном окне» и сценариев (профили, трей, автообновление). Код не копировался.
- [Flowseal](https://github.com/Flowseal) — zapret и tg-ws-proxy.
- INCY — VPN-клиент (не входит в репозиторий).

## Лицензия

MIT. Сторонние инструменты (zapret, tg-ws-proxy, INCY) не входят в репозиторий.
