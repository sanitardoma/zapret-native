# Публикация на GitHub

Репозиторий уже подготовлен: исходники, документация, скриншоты, CI, лицензия,
шаблоны issue и скрипт публикации.

## Способ А — через веб (без git)

1. GitHub → **New repository** → имя `zapret-native`.
2. Описание: `Нативная оболочка обхода DPI для Windows: zapret, VPN INCY и Telegram tg-ws-proxy`.
3. Public, без README/gitignore (они уже есть).
4. **Add file → Upload files** → перетащите содержимое этой папки (или загрузите ZIP и
   распакуйте: `github-zapret-native.zip`).
5. Topics: `zapret`, `dpi-bypass`, `windows`, `wpf`, `vpn`, `telegram`, `tg-ws-proxy`, `discord`.
6. Releases → **Draft a new release** → tag `v3.13.0` → прикрепите
   `dist/ZapretNative-3.13.0.zip` → описание из `CHANGELOG.md`.

## Способ Б — git + gh

```powershell
winget install --id Git.Git -e
winget install --id GitHub.cli -e
gh auth login

cd "C:\Users\User\Documents\Проект по умолчанию\запрет\github\zapret-native"
.\publish-github.ps1 -Owner sanitardoma
# с релизом:
.\publish-github.ps1 -Owner sanitardoma -Release
```

Скрипт заменит `sanitardoma/zapret-native` в README на реальный репозиторий, сделает коммит,
создаст репозиторий, отправит код, добавит topics и (по флагу `-Release`) опубликует
релиз с ZIP.

## Способ В — вручную git

```powershell
cd "C:\Users\User\Documents\Проект по умолчанию\запрет\github\zapret-native"
git init -b main
git add -A
git commit -m "ZapretNative 3.13.0"
git remote add origin https://github.com/sanitardoma/zapret-native.git
git push -u origin main
```

## После публикации

- Замените бейджи в README: `sanitardoma/zapret-native` → `sanitardoma/zapret-native`.
- Включите **Settings → Pages** (необязательно) или оставьте README главной страницей.
- Включите **Security → Private vulnerability reporting**.
- Проверьте Actions: workflow `build` должен пройти на `windows-latest`.