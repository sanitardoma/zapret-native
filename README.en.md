# Zapret — native DPI-bypass shell for Windows

Native C#/WPF app that manages [zapret](https://github.com/Flowseal/zapret-discord-youtube)
DPI bypass, INCY VPN and the [tg-ws-proxy](https://github.com/Flowseal/tg-ws-proxy)
Telegram bridge. Everything runs locally: no accounts, no cloud, no telemetry.

![Home](screenshots/home.png)

## Features

- **Preset auto-selection** with 1–3 runs per candidate, median score and stability;
  network fingerprint (gateway OUI + subnet + DNS + MTU) binds a preset to a network,
  not to its name; time-of-day presets.
- **DPI diagnosis**: explains RST / timeout / DNS / UDP failures and suggests strategies.
- **Health score 0–100** from reachability, speed, ping and preset stability.
- **Telegram**: download (SHA-256 verified), start, capture `tg://` link from the proxy
  config, open in Telegram, watchdog restart.
- **VPN (INCY)**: start/stop, SOCKS5 port, Discord route diagnostics.
- **Phone LAN proxy**: mandatory password (DPAPI), localhost-only by default.
- **Reliability**: config snapshots with rollback, crash black box, problem report,
  update guard with automatic rollback, zapret update with list migration.
- **UX**: tray, hotkeys, command palette `Ctrl+K`, schedule, speed watchdog,
  anti-cheat pause, RU/EN UI (partial), dark/light theme.

## Quick start

1. Download `ZapretNative-<version>.zip` from [Releases](../../releases) and unpack.
2. Run `ZapretNative.exe` as administrator.
3. Point the first-run wizard to your zapret folder.
4. Press **“Подобрать и включить”** (scan and enable) on Home.

## Build

```powershell
powershell -ExecutionPolicy Bypass -File .\native\Build-Native.ps1
```

Requires Windows 10/11 x64 and .NET Framework 4.8 (`csc.exe`); no external packages.
Tests: `powershell -ExecutionPolicy Bypass -File .\native\ci\build-and-test.ps1`.

## Requirements

Windows 10/11 x64, admin rights for WinDivert/winws2, zapret 2.0.0+, optional INCY
and tg-ws-proxy (can be downloaded in-app).

## Limitations

Not a VPN service; DPI bypass depends on your ISP. TUN mode is managed inside INCY.
Windows-only, no code signing (SmartScreen may warn).

## Acknowledgements

- [Blazeeers/bypass-tray](https://github.com/Blazeeers/bypass-tray) — the "everything in
  one window" UI concept and scenario set inspired this project (MIT; no code copied).
- [zapret](https://github.com/Flowseal/zapret-discord-youtube) and
  [tg-ws-proxy](https://github.com/Flowseal/tg-ws-proxy) by Flowseal.
- INCY — VPN client (not bundled).

## License

MIT. Third-party tools (zapret, tg-ws-proxy, INCY) are not bundled.