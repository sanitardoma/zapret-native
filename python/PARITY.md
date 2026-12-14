# Паритет C# и Python-версий

Правило проекта (с 11.12.2026): **основная версия — Python (`python/`)**, C#/WPF (`native/`)
поддерживается как вторичная и получает те же функции, когда это возможно. Любая правка
сначала делается в Python, проверяется тестами, потом переносится в C#. Python-версия — 4.9.1
(релиз `v4.9.1`). C#-версия остаётся 4.7.2 и по указанию пользователя в этом релизе не менялась;
переносить правки в C# пока не нужно.

## 1. Как переносить правку из Python в C#

1. Измените **Python-версию** и прогоните проверки:
   ```powershell
   py -m pytest -q --basetemp=.tmp\pt
   py -m ruff check zapret_py tests webui
   py -m zapret_py.webui --demo --screen settings --out ..\..\work\check.html
   ```
2. Найдите в таблице ниже C#-аналог и внесите ту же правку **тем же порядком строк**:
   структура web-UI повторяет DOM bypass-tray (CSS взят оттуда, MIT), а `Screens.cs` —
   вторичная версия: при переносе сверяйтесь с разметкой `python/webui/css` и экранов.
3. Если менялись цвета, отступы, размеры или шрифты — правьте `webui/app.css` и
   `zapret_py/webui_kit.py` (там `Theme.cs` и `Ui.cs`), а не отдельные экраны.
4. Соберите C# и прогоните его self-tests:
   `native\Build-Native.ps1`, затем `ZapretNative.exe --no-elevate --selftest:unit` (и другие режимы).
5. Сверьте вид: скриншоты `native/screenshots/*.png` сняты на 120 % DPI.
   Рендер Python для сравнения — headless Edge с тем же масштабом:
   ```powershell
   msedge --headless=new --force-device-scale-factor=1.2 --window-size=1167,771 `
     --screenshot=out.png --disable-features=OverlayScrollbar,FluentOverlayScrollbar check.html
   ```
6. Обновите `CHANGELOG.md` (разделы Python и C#) и, если менялся вид, скриншоты в `docs/`.

## 2. Карта файлов

| C# (`native/src/`) | Python (`python/`) | Что повторяет |
|---|---|---|
| `Theme.cs` | `webui/app.css` (`[data-theme]`), `webui_kit.py` (палитра) | цвета, тёмная и светлая темы |
| `Loc.cs` | `zapret_py/loc.py` (генерируется `work/gen_loc.py`) | переводы RU → EN |
| `Ui.cs` | `zapret_py/webui_kit.py` | карточки, чипы, кнопки, переключатели, поля, иконки |
| `MainWindow.cs` | `zapret_py/webui_shell.py` | боковая навигация, шапка, статус, кнопки окна |
| `Screens.cs` → `DashboardScreen` | `webui_screens.py` | Главная: здоровье, схема, проверки, сценарии, подбор |
| `Screens.cs` → `ProfilesScreen` | `webui_profiles.py` | Профили сервисов |
| `Screens.cs` → `VpnScreen` | `webui_profiles.py` | VPN и Telegram |
| `Screens.cs` → `DiagnosticsScreen` | `webui_diag.py` | Диагностика |
| `Screens.cs` → `JournalScreen` | `webui_diag.py` | Журнал: фильтр, поиск, очистка |
| `Screens.cs` → `SettingsScreen` | `webui_settings.py` | Настройки: 9 секций |
| `WizardWindow.cs` | `webui_dialogs.py` (`build_wizard`) | мастер первого запуска, 4 шага |
| `PaletteWindow.cs` | `webui_dialogs.py` (`build_palette`) | палитра Ctrl+K, 15 команд |
| `Engine.cs` (`App`) | `zapret_py/webui.py` (`UiState`, `Api`, `ScanView`) | состояние, действия, подбор, проверки |
| `Engine.cs` (`Watch`, отпечаток) | `behaviors.py` (`Ticker`), `netinfo.py` | расписание, сети, часы, античит, отпечаток |
| `MainWindow.cs` (трей) | `webui_tray.py` | меню, значок, уведомления |
| `Platform.cs` (DoH, ipset, IncyInfo) | `zapret_tools.py` | DoH, ipset, версии, обновление zapret |
| — (скрытый запуск процессов) | `winproc.py` | `CREATE_NO_WINDOW`, Toolhelp32, `TerminateProcess` |
| `Model.cs` (`Profiles`) | `webui_profiles.py` (`PROFILES`) | каталог профилей |
| `HealthScore.cs` | `zapret_py/health.py` | оценка 0–100 и подписи |
| `ConfigStore.cs` | `zapret_py/config.py` | config.json, поля и значения по умолчанию |
| `engine.py` (Python) | `zapret_py/engine.py` | запуск winws2, драйвер |
| `Scanner.cs` | `zapret_py/scanner.py` + `ScanView` | подбор пресета |

## 3. Что совпадает

- Состав экранов, порядок карточек и строк, тексты, подсказки, бейджи.
- Размеры: боковая панель 232, шапка 64, отступы 24/10/18, карточки с радиусом 14 и
  рамкой 1, переключатели 42×24, чипы и кнопки — числа из `Ui.cs`.
- Цвета из `Theme.cs`, включая прозрачные подложки (`GreenBg` = `rgba(...,0.165)`).
- Иконки — те же геометрии WPF (`Ui.Icon`), нарисованы SVG с той же толщиной штриха.
- Поведение: подбор с прогрессом и отменой, проверки в фоне, обновление статусов раз в
  секунду, тема, шаги мастера, фильтр журнала, сценарии, «Отключить всё».

## 4. Отличия по устройству (осознанные)

| C# | Python | Почему |
|---|---|---|
| Отдельные окна мастера и палитры | Оверлеи внутри окна | pywebview держит одно окно; размеры и тексты те же |
| WPF-рендеринг | WebView2 + CSS | шрифт и метрики чуть отличаются (±1–2 px) |
| Нативные полосы прокрутки WPF | стилизованные под WPF | Chromium не рисует стрелки прокрутки |
| Трей — `NotifyIcon` | `pystray` (если установлен) | зависит от окружения |

## 5. Функциональные пробелы Python-версии

Закрыто в 0.5.0 (было в этом списке):

- DNS over HTTPS — состояние `netsh dns show global` и переключение, как `NetworkInfo.SetDoh`;
- ipset — состояние `ipset-all.txt` (loaded / stub / empty) и восстановление из `.backup`;
- TUN INCY — режим читается из `%LOCALAPPDATA%\INCY\preferences.json`, как `IncyInfo`;
- обновление zapret с GitHub — скачивание релиза, распаковка рядом, перенос пользовательских
  списков и `utils/*.enabled`, переключение папки; подтверждение спрашивается до загрузки;
- подготовка обновления exe по манифесту: скачивание с проверкой SHA-256 и `apply-update.cmd`;
- глобальные горячие клавиши — `Ctrl+Alt+Z/V/D` регистрируются при старте и при переключении.

Остаётся единственное отличие, которого нет и в C#:

- переключение TUN-режима INCY из программы — C#-версия тоже только читает режим
  (`IncyInfo.TunnelText`), поэтому паритет сохранён.

Функциональный и интерфейсный паритет достигнут; далее правки идут по правилу
«сначала C#, потом Python».

Эти пункты — очередь переноса; при переносе сначала делаем C#-поведение, потом здесь.
