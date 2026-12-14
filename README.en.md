# Zapret — DPI-bypass shell for Windows

DPI bypass for Windows: [zapret](https://github.com/Flowseal/zapret-discord-youtube)
(winws2), **Xray** built-in, **INCY** and any local SOCKS5/HTTP client (v2rayN,
NekoRay, Clash/Mihomo, sing-box, Hiddify, Shadowsocks, Outline) (VLESS / VMess / Trojan / Shadowsocks),
a full **TUN mode** (tun2socks + wintun), the
[tg-ws-proxy](https://github.com/Flowseal/tg-ws-proxy) Telegram bridge and the
**Re:filter** blocked-domain list (~81k domains). A component manager checks versions
and updates zapret, Xray, tg-ws-proxy, tun2socks and the list for you.

The web UI follows [Blazeeers/bypass-tray](https://github.com/Blazeeers/bypass-tray)
(CSS and markup, MIT): a route diagram with per-path speeds, latency and the
**“Routes & obstacles”** panel (status, speed, ping, the reason for a failure and
the action to fix it), scenario chips, service profiles, accordion settings and
built-in help.

- **[`python/`](python/)** — **primary version 4.9.1**: web UI (pywebview) and tkinter GUI.
- **[`native/`](native/)** — C#/WPF version 4.7.2 (secondary; unchanged in 4.9.x by request).

Python releases 4.8+ (including the current 4.9.x) ship `ZapretPython.exe`;
C#/WPF 4.7.2 remains the separate `ZapretNative-4.7.2.zip` in release `v4.7.2`.
Everything runs locally: no accounts, no cloud, no telemetry.

![Home](screenshots/home.png)

## Features

- **Preset auto-selection** with 1–3 runs per candidate, median score and stability;
  network fingerprint (gateway OUI + subnet + DNS + MTU) binds a preset to a network,
  not to its name; time-of-day presets; rollback when a switch makes things worse.
- **DPI diagnosis**: explains RST / timeout / DNS / UDP failures and suggests strategies.
- **Health score 0–100** from reachability, speed, ping and preset stability.
- **VPN**: Xray, INCY or any local SOCKS5/HTTP client — import `vless://`, `vmess://`, `trojan://`, `ss://`
  links and subscriptions, pick a server, local SOCKS5, Re:filter split.
- **TUN mode** (tun2socks + wintun): full tunnel with a /32 anti-loop route to the VPN
  server; requires administrator rights and stops the DPI bypass while it runs.
- **Component manager**: versions and one-click updates for zapret, Xray, tg-ws-proxy,
  tun2socks and the Re:filter list; ~81k blocked domains with a home-screen counter.
- **Per-path speeds** (KB/s) on the diagram: VPN from Xray stats, bypass from the winws
  process counters, "direct" as an interface-based estimate.
- **Routes & obstacles** on Home: Direct, DPI bypass, VPN, Telegram and TUN with
  active status, speed ↓/↑, ping, a plain-language obstacle, advice and an action.
  Target cards show the failure cause; Xray shows TCP health of the selected server.
- **Built-in help and tooltips**: “How to read the diagram”, health score, autoscan
  and checks explained; instructions on Profiles, Settings, Diagnostics and Journal.
- **Security and data**: DPAPI-encrypted secrets in `config.json` (`secret_box`),
  redacted problem reports, pre-save config snapshots, idempotent config migrations 1→5.
- **Telegram**: download (SHA-256 verified), start, capture the `tg://` link from the
  proxy config, open in Telegram, watchdog restart.
- **Phone LAN proxy**: mandatory password (DPAPI), localhost-only by default.
- **Reliability**: config snapshots with rollback, crash black box, problem report,
  update guard with automatic rollback, zapret update with list migration.
- **UX**: tray, hotkeys, command palette `Ctrl+K`, schedule, speed watchdog,
  anti-cheat pause, RU/EN UI (partial), dark/light theme.

## Quick start (Python — primary)

1. Download `ZapretPython.exe` from [Releases](../../releases) (`v4.9.1`).
2. Run it **as administrator** (WinDivert driver).
3. First-run wizard: choose the zapret folder (or download it) → check the driver → done.
4. Press **“Подобрать и включить”** (scan and enable) on Home.
5. Optional: VPN → Xray / INCY / custom client, Telegram → download `tg-ws-proxy`, Settings → Components.

The C# build (`ZapretNative-4.7.2.zip` → `ZapretNative.exe`) works the same way.

## Build

```powershell
# Python (primary)
cd python
py -m pytest -q --basetemp=.tmp\pt
py -m PyInstaller --noconfirm --clean --onefile --windowed --name ZapretPython `
  --add-data "webui;webui" --collect-submodules webview.platforms `
  --collect-submodules webview.lib --hidden-import pystray._win32 --hidden-import PIL.Image app.py

# C#/WPF (secondary)
powershell -ExecutionPolicy Bypass -File .\native\Build-Native.ps1
```

Requires Windows 10/11 x64 and .NET Framework 4.8 (`csc.exe`) for the C# build; no
external packages. C# tests: `powershell -ExecutionPolicy Bypass -File .\native\ci\build-and-test.ps1`.

## Requirements

Windows 10/11 x64, admin rights for WinDivert/winws2 (and for TUN), zapret 2.0.0+,
optional INCY, Xray, tg-ws-proxy, tun2socks + wintun — all can be installed in-app.

## Limitations

Not a VPN service; DPI bypass depends on your ISP. TUN mode needs administrator rights
and a running VPN (Xray, INCY or a custom SOCKS5 client); starting a TUN tunnel was not verified on every
configuration. The C#/WPF version keeps the older WPF interface and lags behind Python
in features. Windows-only, no code signing (SmartScreen may warn).

## Acknowledgements

- [Blazeeers/bypass-tray](https://github.com/Blazeeers/bypass-tray) — web UI base:
  CSS tokens/components and layout are taken from the project under MIT (see
  [THIRD_PARTY.md](THIRD_PARTY.md)).
- [zapret](https://github.com/Flowseal/zapret-discord-youtube) and
  [tg-ws-proxy](https://github.com/Flowseal/tg-ws-proxy) by Flowseal.
- [Xray-core](https://github.com/XTLS/Xray-core) (MPL-2.0),
  [tun2socks](https://github.com/xjasonlyu/tun2socks) (MIT), WinTun (wintun.net),
  [Re-filter-lists](https://github.com/1andrevich/Re-filter-lists) (MIT).
- INCY and third-party VPN clients — not bundled.

## License

MIT. Third-party tools (zapret, tg-ws-proxy, INCY, Xray, tun2socks, WinTun) are not
bundled and are downloaded from their official sources on demand.
