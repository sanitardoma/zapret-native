# Архитектура

> В репозитории две реализации: `native/` — Python-версия (обход, Telegram,
> LAN-прокси, GUI), `native-csharp/` — C#/WPF-версия 3.13.1, описанная ниже.

Приложение — WPF без XAML: интерфейс строится кодом (`Screens.cs`, `Ui.cs`, `Theme.cs`).
Один процесс, права администратора, единственный экземпляр (мьютекс), трей через
`NotifyIcon`.

## Поток данных

1. `ConfigStore` читает `bin\config.json` (схема v4), применяет миграции и отдаёт `AppConfig`.
2. `App` собирает движки: `ZapretEngine`, `PresetScanner`, `IncyEngine`, `TgBridge`,
   `LanProxy`, `Journal`, `BlackBox`, `ConfigHistory`.
3. UI (`MainWindow` + экраны) вызывает методы `App`; долгие операции уходят в `Task`,
   результат возвращается через `Dispatcher`.
4. Фоновые тики (`Watch`, раз в секунду): расписание, профили сетей, сторож скорости,
   античит, откат, сторож Telegram, пресет по времени суток, сторож winws2.

## Модули

| Файл | Роль |
|---|---|
| `Program.cs` | точка входа, режимы `--selftest:*`, `--ensure`, защита обновления |
| `Engine.cs` | `App`, `Journal`, сценарии, тики, здоровье, отчёты |
| `Model.cs` | `AppConfig`, цели, история, снимки |
| `ConfigStore.cs` | чтение/запись, миграции, автозапуск, безопасные пути |
| `ZapretEngine.cs` | запуск `winws2` напрямую или через `.bat`, драйвер, вывод |
| `PresetParser.cs` | разбор `.bat` в командную строку winws2 |
| `Scanner.cs` | подбор пресетов, повторные прогоны, медиана, стабильность |
| `Diagnosis.cs` | классификация отказов проверок |
| `HealthScore.cs` | оценка 0–100 |
| `CheckEngine` / `SpeedEngine` | проверки целей и замер скорости |
| `ZapretLists.cs` | домены, ipset, QUIC, перезапуск Discord |
| `Telegram.cs` | `tg-ws-proxy`: загрузка, запуск, ссылка, сторож |
| `IncyEngine` / `Platform.cs` | VPN, сеть, IPv6, DoH, MTU, LAN-прокси, хоткеи |
| `ConfigHistory.cs` | снимки конфига и откат |
| `UpdateGuard.cs` / `AppUpdater.cs` | откат версии и автообновление |
| `BlackBox.cs` | кольцевой буфер журнала и дампы |
| `HashUtil.cs` | SHA-256 |
| `PaletteWindow.cs` | командная палитра `Ctrl+K` |
| `Loc.cs` | словарь локализации (ru/en) |

## Конфиг и данные

```
native\bin\
  ZapretNative.exe
  config.json          # схема v4, секреты в DPAPI
  data\
    zapret-native.log  # журнал
    winws.log          # вывод winws2
    winws-command.txt  # последняя команда
    history\           # снимки config-*.json
    previous\          # предыдущий exe для отката
    update-state.json  # счётчик неудачных запусков
    blackbox-*.txt     # дампы
    problem-*.txt      # отчёты «плохо работает»
  tools\tg-ws-proxy\   # скачанный мост
```

## Самопроверки

`--selftest:unit|stress|cmd|lan|tg|tgd|diag|blackbox|history|report|updateguard|tod|net|fp|all|speed|checks|quic|exit`.
Полный набор — `native\ci\build-and-test.ps1`.