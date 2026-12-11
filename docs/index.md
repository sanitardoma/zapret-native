# Запрет — обход блокировок DPI для Windows

Две реализации с одинаковым набором функций:

- **Python 0.5.17 — основная** (`python/`): web-UI (pywebview) и tkinter-GUI;
- **C#/WPF 3.13.9 — вторичная** (`native/`).

Внутри — обход DPI на базе [zapret](https://github.com/Flowseal/zapret-discord-youtube)
(winws2), VPN-клиент INCY и Telegram-мост
[tg-ws-proxy](https://github.com/Flowseal/tg-ws-proxy).
Всё локально: без аккаунтов, облака и телеметрии.

![Демо](assets/demo.gif)

## Возможности

- **Автоподбор пресета** с прогонами и стабильностью, привязка к отпечатку сети,
  пресеты по времени суток.
- **Диагноз DPI** (RST / таймаут / DNS / UDP) с рекомендацией стратегий.
- **Здоровье соединения 0–100** из доступности, скорости, пинга и стабильности.
- **Telegram** через `tg-ws-proxy`: скачивание с проверкой SHA-256, запуск, ссылка
  `tg://`, открытие в Telegram, сторож.
- **VPN INCY**, LAN-прокси для телефона с обязательным паролем.
- **Надёжность**: снимки настроек с откатом, чёрный ящик, отчёт «плохо работает»,
  защита от плохого обновления, автообновление по манифесту.
- **UX**: трей, горячие клавиши, командная палитра `Ctrl+K`, расписание, тёмная/светлая тема.

## Быстрый старт

1. Скачайте `ZapretPython.exe` из [Releases](https://github.com/sanitardoma/zapret-native/releases)
   (основная версия) или `ZapretNative-3.13.9.zip` (C#-версия).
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