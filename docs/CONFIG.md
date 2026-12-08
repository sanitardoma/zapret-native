# Конфигурация

C#-версия: `native-csharp\bin\config.json`; Python-версия: `%LOCALAPPDATA%\ZapretPy\config.json`, схема `ConfigVersion = 4`.
Секреты (`LanProxyPasswordEnc`) хранятся в DPAPI; открытый пароль удаляется миграцией.

## Основные поля

| Поле | Смысл |
|---|---|
| `ZapretDir` | папка zapret с `winws2.exe`, `lua`, `lists` |
| `Preset` | текущий пресет `.bat` |
| `AutoScan` / `ScanCandidates` | подбор при включении и ограничение числа кандидатов |
| `ScanRuns` | прогонов на пресет (1–3) для стабильности |
| `ScanBudgetSeconds` | бюджет подбора |
| `TlsMode` | `12` / `13` / `auto` — профиль TLS для проверок (по умолчанию 12) |
| `Targets` | цели проверок (имя, URL, тип) |
| `CheckTimeoutSeconds`, `CheckAttempts` | таймаут и повторы |
| `SpeedTestUrl`, `SpeedTestBytes`, `SpeedWatch*` | замер скорости и сторож |
| `Schedule*`, `ScheduleOn2/Off2` | расписание (два окна) |
| `NetworkPresets`, `NetProfilesEnabled` | профили сетей по имени |
| `FingerprintPresets` | профили по отпечатку сети |
| `HourPresets`, `TimeOfDayPresets` | пресеты по часам |
| `QuicDiscord`, `QuicBlock*` | блокировка QUIC |
| `DirectWinws`, `ExtraArgs` | прямой запуск winws2 и доп. аргументы |
| `TgExe`, `TgPort`, `TgArgs`, `TgLink`, `TgAutoStart`, `TgWatchdog` | Telegram-мост |
| `IncyExe`, `IncyPort`, `SystemProxy` | INCY |
| `LanProxy*` | LAN-прокси: порт, логин, пароль (DPAPI), доступ из сети |
| `RollbackOnWorse`, `PreviousPreset`, `LastOkCount`, `LastStability` | откат и здоровье |
| `AntiCheatPause`, `AntiCheatList` | пауза на античит |
| `Autostart`, `AutostartBoot`, `AutoRestart`, `Watchdog*` | автозапуск и сторож |
| `Hotkeys`, `HotkeyBypass/Vpn/Discord` | горячие клавиши |
| `Lang`, `Theme` | язык (`ru`/`en`) и тема |
| `UpdateManifestUrl` | URL манифеста автообновления (пример: `https://raw.githubusercontent.com/sanitardoma/zapret-native/main/update-manifest.json`) |

## Каталоги

- `bin\data\zapret-native.log` — журнал (ротация 2 МБ, `.bak`).
- `bin\data\winws.log`, `winws-command.txt` — вывод и команда пресета.
- `bin\data\history\config-*.json` — снимки настроек (до 20).
- `bin\data\previous\ZapretNative.exe` — предыдущая версия для отката.
- `bin\data\update-state.json` — счётчик неудачных запусков после обновления.
- `bin\tools\tg-ws-proxy\` — скачанный Telegram-мост.

## Миграции

При загрузке старые схемы обновляются: v2→v3 (профили сетей), v3→v4 (секреты,
откат, античит, горячие клавиши, история скорости). Перед изменением файла создаётся
копия `.before-import` при импорте и снимок в `history` при каждом сохранении.