# Запрет — Python-версия

Экспериментальный порт нативного приложения (C#/WPF) на Python: то же ядро обхода DPI,
но без .NET. Управляет [zapret](https://github.com/Flowseal/zapret-discord-youtube)
через `winws2.exe`.

![GUI](docs/screenshot.png)

## Что уже перенесено

- **Конфиг** (`config.py`): JSON, атомарная запись, резервная копия, автоопределение
  папки zapret (выбирает самую свежую версию с `bin\winws2.exe`).
- **Журнал** (`journal.py`): кольцевой буфер 800 строк, запись в файл с ротацией.
- **Парсер пресетов** (`presets.py`): порт `PresetParser.cs` — склейка строк с `^`,
  опрос переменных из `service.bat`, подстановка `%~dp0`, `%BIN%`, `%LISTS%`, `%LUA%`,
  `%GameFilter%`, обрезка cmd-пайпов. **24 из 24** пресетов zapret 2.0.0 разбираются.
- **Движок** (`engine.py`): запуск/остановка `winws2` без окна, вывод в `winws.log`,
  состояние драйвера WinDivert, служба `zapret` и чужие процессы `winws` — отдельно.
- **Проверки** (`checks.py`): HTTP с TLS 1.2 (как в C#-версии), классификация причин
  (RST / таймаут / DNS / TLS / HTTP), STUN для голоса, замер скорости.
- **Автоподбор** (`scanner.py`): прогоны 1–3, медиана, стабильность, счёт
  `ratio*100000 + min(Mbps,300)*100 + pingBonus`; восстановление пресета после скана.
- **Поведение C# 3.13.1** (`behaviors.py`): расписание включения/выключения (два окна),\n  профили сетей и часов, пауза при античите, сторож скорости, автозапуск, импорт\n  `config.json` от C#-версии (`import-csharp`).\n- **QUIC-блок** (`quic.py`): правила брандмауэра UDP/443 для браузеров и Discord.\n- **Системный прокси** (`sysproxy.py`): снимок/включение SOCKS/откат WinINET.\n- **INCY VPN** (`incy.py`): статус, запуск и остановка клиента.\n- **Горячие клавиши** (`hotkeys.py`): RegisterHotKey с разбором комбинаций.\n- **Мастер первого запуска** (`wizard.py`) и локализация RU/EN (`locale.py`).\n- **Трей** (`tray.py`, pystray) и проверка обновлений (`updateguard.py`).\n- **Обновления** (`updateguard.py`): проверка манифеста, SHA-256, `stage_update` с cmd-скриптом замены exe.\n- **Web-интерфейс** (`webui/`, pywebview): макет C#-версии с сайдбаром, схемой, здоровьем и сценариями; `zapret-py webui`.\n- **Диагноз DPI** в CLI: причины и рекомендации (split/fake, oob/autottl, udp/discord).
- **CLI** (`cli.py`) и **GUI** (`gui.py`, tkinter): состояние, проверки, подбор, журнал,
  настройки; тёмная тема.
- **Тесты** (`tests/`): pytest — парсер, конфиг, счёт и стабильность.

## Отношение к C#-версии

Папка `native/` — эта Python-версия. Папка `native-csharp/` — прежняя нативная
C#/WPF-версия 3.13.1 (собрана в релизе). Обе используют один и тот же zapret.

## Чего пока нет (честно)

LAN-прокси для телефона, Telegram-мост `tg-ws-proxy`, VPN INCY, QUIC/ipset, история
настроек, чёрный ящик, автообновление, автозапуск, профили сетей и по часам,
английский интерфейс. Это следующие этапы; C#-версия остаётся полной.

## Требования

- Windows 10/11, Python 3.11+ (проверено на 3.15.2).
- Установленный [zapret 2.0.0+](https://github.com/Flowseal/zapret-discord-youtube).
- Права администратора — только для `on` и `scan` (WinDivert).

## Готовый exe

Собранный `ZapretPython.exe` (Windows x64, без установленного Python) лежит в
preview-релизе: https://github.com/sanitardoma/zapret-native/releases/tag/python-v0.3.3
(ассеты `ZapretPython.exe` и `SHA256SUMS-python.txt`).

Собрать самому:

```powershell
.\native\build.ps1 -Exe
# результат: native\dist\ZapretPython.exe
```
## Запуск

```powershell
cd python
py -m zapret_py status
py -m zapret_py presets
py -m zapret_py check
py -m zapret_py diagnose
py -m zapret_py scan --enable      # нужен администратор
py -m zapret_py gui
```

Путь к zapret можно указать явно: `py -m zapret_py --zapret "C:\zapret-discord-youtube-2.0.0" status`.
Настройки: `%LOCALAPPDATA%\ZapretPy\config.json`.

## Тесты

```powershell
cd python
py -m pytest -q
```

Проверка разбора реальных пресетов использует установленный zapret (иначе тест
пропускается).

## Отличия от C#-версии

- Интерфейс проще: один экран с вкладками, без анимаций и кастомной отрисовки.
- Нет трея и горячих клавиш.
- Проверки и скан выполняются в фоновых потоках, UI обновляется через очередь.

## Лицензия

MIT. zapret — сторонний проект Flowseal, в репозиторий не входит.
