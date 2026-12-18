# Changelog

## 1.0.1
- Исправлен запуск: у `Adw.WindowTitle` нет свойства `description` (TypeError при создании окна);
  использованы `title`/`subtitle` с фолбэком для libadwaita < 1.4.

## 1.0.0
- Первый релиз: автообнаружение браузеров (pacman/Flatpak/Snap/AppImage/PATH/custom),
  правила (подстрока/домен/маска/regex + источник), профили Firefox/Chromium,
  аргументы и app-режим, окно выбора (1–9/Enter/Esc/таймаут/запомнить),
  тёмная тема, тестер с трассировкой, журнал, экспорт/импорт,
  set-default/restore-default, PKGBUILD и make install.
