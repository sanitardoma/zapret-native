# Сборка и тесты

## Две реализации

- `python/` — **основная версия**: `py -m pytest -q`, `py -m ruff check zapret_py tests webui`,
  запуск `py -m zapret_py gui` или `py -m zapret_py.cli webui`.
- `native/` — C#/WPF-версия (вторичная): `.\native\Build-Native.ps1`, self-tests.

## Сборка

```powershell
powershell -ExecutionPolicy Bypass -File .\native\Build-Native.ps1
```

Скрипт:
1. Находит системный `csc.exe` (.NET Framework 4.8).
2. Компилирует все `native\src\*.cs` с ссылками WPF (`PresentationFramework`, `WindowsBase`,
   `PresentationCore`, `System.Drawing`, `System.Windows.Forms`, `System.Web.Extensions`,
   `System.Security`).
3. Кладёт `native\bin\ZapretNative.exe` и `config.json`, если его нет.

Особенности:
- файлы `.ps1` должны быть в UTF-8 **с BOM** (PowerShell 5.1 иначе ломает кириллицу);
- сборка без NuGet и MSBuild, только `csc`;
- при дублях сборок используется Framework-first разрешение ссылок.

## Тесты

```powershell
# всё: сборка + набор самопроверок
powershell -ExecutionPolicy Bypass -File .\native\ci\build-and-test.ps1

# без пересборки
powershell -ExecutionPolicy Bypass -File .\native\ci\build-and-test.ps1 -SkipBuild

# с сетевыми проверками
powershell -ExecutionPolicy Bypass -File .\native\ci\build-and-test.ps1 -SkipBuild -IncludeNetwork
```

Наборы: `unit` (юнит-проверки), `stress` (параллельные записи конфига), `cmd` (разбор
24 пресетов), `blackbox`, `history`, `report`, `updateguard`, `lan`, `tg`, `quic`
(нужны права администратора). Код возврата 0 — всё прошло.

## CI

GitHub Actions (`.github/workflows/build.yml`) собирает проект и запускает набор
без сетевых проверок на `windows-latest`.

## Версия

- Python (основная): `python\zapret_py\__init__.py` (`__version__`), `python\pyproject.toml`,
  тег `python-v0.5.17`.
- C# (вторичная): `native\src\Engine.cs` (`App.Version`) и `native\src\AssemblyInfo.cs`,
  текущая 3.13.9.

При релизе обновляйте обе версии и `CHANGELOG.md`; теги нумеруются раздельно
(`python-v0.5.x` и C#-релизы).