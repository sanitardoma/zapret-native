# Сторонние материалы

## Компоненты, которые программа скачивает сама

Скачиваются с официальных релизов GitHub и не входят в поставку — но их
лицензии важно знать:

| Компонент | Источник | Лицензия |
|---|---|---|
| zapret | Flowseal/zapret-discord-youtube | MIT |
| Xray-core | XTLS/Xray-core | MPL-2.0 |
| tg-ws-proxy | Flowseal/tg-ws-proxy | MIT |
| tun2socks | xjasonlyu/tun2socks | MIT |
| WinTun (wintun.dll 0.14.1) | wintun.net, зеркало в репозитории appium/appium-ios-tuntap | Prebuilt Binaries License (см. `LICENSE.txt` в архиве WinTun) |
| Список Re:filter | 1andrevich/Re-filter-lists | MIT |

## bypass-tray (CSS и приёмы разметки)

- Проект: **Blazeeers/bypass-tray** — https://github.com/Blazeeers/bypass-tray
- Лицензия: MIT (см. текст ниже)
- Что взято: файлы `python/webui/css/tokens.css`, `app.css`, `map.css` скопированы из
  `src/bypass_tray/web/css/` без изменений (коммит `0bd990c`, версия 2.0.6.1).
  Разметка экранов повторяет DOM образца, алгоритм SVG-линий схемы перенесён
  в `python/webui/app.js` (порт `dashboard.js`: шина, ортогональные ветви,
  сдвиг чипов на линию).

```
MIT License

Copyright (c) 2026 blazeeers

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
