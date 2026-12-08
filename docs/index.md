# Запрет — нативная оболочка обхода DPI для Windows

Нативное приложение (C#/WPF) для управления обходом DPI на базе
[zapret](https://github.com/Flowseal/zapret-discord-youtube), VPN-клиентом INCY и
Telegram-мостом [tg-ws-proxy](https://github.com/Flowseal/tg-ws-proxy).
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

1. Скачайте ZIP из [Releases](https://github.com/sanitardoma/zapret-native/releases) и распакуйте.
2. Запустите `ZapretNative.exe` (UAC → «Да»).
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