# Сборка и тесты

## Две реализации

- `native/` — Python-версия: `python -m pytest -q`, запуск `py -m zapret_py gui`.
- `native-csharp/` — C#/WPF-версия (ниже).

## Сборка

```powershell
powershell -ExecutionPolicy Bypass -File .\native-csharp\Build-Native.ps1
```

Скрипт:
1. Находит системный `csc.exe` (.NET Framework 4.8).
2. Компилирует все `native\src\*.cs` с ссылками WPF (`PresentationFramework`, `WindowsBase`,
   `PresentationCore`, `System.Drawing`, `System.Windows.Forms`, `System.Web.Extensions`,
   `System.Security`).
3. Кладёт `native-csharp\bin\ZapretNative.exe` и `config.json`, если его нет.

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

Версия задаётся в `native\src\Engine.cs` (`App.Version`) и `native\src\AssemblyInfo.cs`;
при релизе обновите обе и `CHANGELOG.md`.