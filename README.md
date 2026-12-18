# LinkTamer

**LinkTamer — маршрутизатор ссылок для Linux (аналог Browser Tamer / vivaldi-url-router).**

Он перехватывает все открываемые ссылки (из мессенджеров, почты, терминала, записок и т.д.)
и отправляет каждую в нужный браузер — по правилам: домен, подстрока, маска или regex.
Профили, приватные окна, app-режим, окно выбора браузера, журнал, GUI на GTK4/libadwaita и CLI.

```
Telegram → youtube.com → mpv? нет → Firefox(профиль Work)
Spotify  → open.spotify.com → Chromium --app
прочее   → браузер по умолчанию или окно выбора
```

---

## Содержание

- [Возможности](#возможности)
- [Требования](#требования)
- [Установка](#установка)
  - [Arch Linux: пакет через makepkg (рекомендуется)](#arch-linux--пакет-через-makepkg-рекомендуется)
  - [Установка без root (Makefile)](#установка-без-root-makefile)
  - [pip / venv](#pip--venv)
- [Первый запуск и активация](#первый-запуск-и-активация)
- [Быстрый старт: 5 минут](#быстрый-старт-5-минут)
- [Правила](#правила)
  - [Типы сопоставления](#типы-сопоставления)
  - [Порядок и приоритет](#порядок-и-приоритет)
  - [Поле «Источник»](#поле-источник)
  - [Действия правила](#действия-правила)
- [Браузеры](#браузеры)
  - [Автоопределение](#автоопределение)
  - [Ручное добавление и скрытие](#ручное-добавление-и-скрытие)
  - [Профили](#профили)
  - [Приватный режим](#приватный-режим)
  - [App-режим (--app)](#app-режим---app)
- [Окно выбора (picker)](#окно-выбора-picker)
- [Настройки](#настройки)
- [CLI](#cli)
- [Файлы конфигурации и журнал](#файлы-конфигурации-и-журнал)
- [Интеграция с окружением рабочего стола](#интеграция-с-окружением-рабочего-стола)
- [Частые проблемы (Troubleshooting)](#частые-проблемы-troubleshooting)
- [Разработка](#разработка)
- [Архитектура](#архитектура)
- [Лицензия](#лицензия)

---

## Возможности

- **Правила маршрутизации** сверху вниз, первое совпадение выигрывает; типы:
  `contains` (подстрока), `domain` (домен + поддомены), `wildcard` (маска `*.site.com/*`), `regex`.
- **Условие по приложению-источнику** (regex): «всё из Telegram — в один браузер».
- **Поддержка профилей**: авточтение `profiles.ini` (Firefox-семейство: Firefox, LibreWolf, Floorp, Zen, Waterfox, Mullvad, IceCat) и `Local State` (Chromium-семейство: Chrome, Chromium, Brave, Edge, Vivaldi, Opera, Thorium, ungoogled), включая **Flatpak-версии**.
- **Приватный режим** (`--private-window` / `--incognito`) и **app-режим** (`--app=` для Chromium).
- **Окно выбора браузера**, если правило не найдено — с таймаутом и флажком
  «запомнить для этого домена» (автоматически создаёт правило).
- **Журнал** всех открытых ссылок: время, URL, источник, сработавшее правило, браузер.
- **GUI** на GTK4 + libadwaita: страницы Правила / Браузеры / Настройки, тёмная тема.
- **CLI**: `open`, `test`, `list`, `doctor`, `status`, `set-default`, `restore-default`.
- **Безопасность**: запускаются только схемы из белого списка (`http`, `https`, опционально другие); никаких `shell=True`.
- Ничего не ломает: `linktamer restore-default` возвращает прежний браузер по умолчанию.

## Требования

| Компонент | Зачем | Версия |
|---|---|---|
| Python | ядро и CLI | ≥ 3.10 |
| GTK 4 + libadwaita | GUI | GTK ≥ 4.10, Adw ≥ 1.2 |
| python-gobject (gi) | привязки GTK к Python | ≥ 3.42 |
| xdg-utils | определение/смена браузера по умолчанию | любая |
| Рабочий стол | X11 или Wayland (+ xdg-desktop-portal желательно) | — |

Проверить окружение одной командой: `linktamer doctor`.

## Установка

### Arch Linux: пакет через makepkg (рекомендуется)

```bash
git clone https://github.com/<you>/linktamer.git ~/linktamer   # или скачайте zip и распакуйте
cd ~/linktamer/packaging
makepkg -si
```

Что делает PKGBUILD:
- ставит пакет `linktamer` (зависимости `python gtk4 libadwaita python-gobject xdg-utils` подтягиваются автоматически);
- кладёт код в `/usr/lib/pythonX.Y/site-packages/linktamer`, бинарник-обёртку в `/usr/bin/linktamer`;
- регистрирует `dev.linktamer.desktop` и иконку, хуки pacman обновят MIME-кэш.

Пересборка после правок исходников:

```bash
cd ~/linktamer/packaging
makepkg -si --cleanbuild --rmdeps
```

> ⚠️ Перед сборкой замените placeholder `github.com/yourname/linktamer` в `packaging/PKGBUILD`
> на реальный URL (или удалите строку `url=` — на сборку это не влияет).

### Установка без root (Makefile)

Ставится в `~/.local` (код — в `~/.local/lib/linktamer`, команда — в `~/.local/bin/linktamer`):

```bash
cd ~/linktamer
make install          # установка
make test             # pytest (если установлен)
make uninstall        # удаление
```

Убедитесь, что `~/.local/bin` есть в `PATH`.

### pip / venv

Для проверки и разработки (без интеграции `.desktop` в систему):

```bash
cd ~/linktamer
python -m venv .venv && source .venv/bin/activate
pip install -e .
linktamer doctor
```

Можно и вовсе без установки: `python -m linktamer …` из корня проекта.

## Первый запуск и активация

1. Запустите диагностику:

   ```bash
   linktamer doctor
   ```

   Он проверит gi/GTK4/libadwaita, xdg-utils, наличие `.desktop`-файла и покажет,
   назначен ли LinkTamer обработчиком `http/https`.

2. Сделайте LinkTamer браузером по умолчанию:

   ```bash
   linktamer set-default
   ```

   Команда запоминает прежний браузер по умолчанию — его всегда можно вернуть через
   `linktamer restore-default`.

   Вручную (или через GUI):

   ```bash
   xdg-settings set default-url-scheme-handler http dev.linktamer.desktop
   xdg-settings set default-url-scheme-handler https dev.linktamer.desktop
   ```

   В GNOME: *Настройки → Приложения → Стандартные приложения → Интернет → Ссылка* → LinkTamer.
   В KDE: *Параметры системы → Приложения по умолчанию → Веб-браузер* → LinkTamer.

3. Откройте настройки (`linktamer` без аргументов открывает GUI), включите нужные браузеры
   и добавьте первые правила. Готово — все кликабельные ссылки теперь проходят через LinkTamer.

## Быстрый старт: 5 минут

```bash
linktamer doctor                                 # проверка окружения
linktamer set-default                            # сделать LinkTamer обработчиком http/https
linktamer list                                   # что нашлось автоматически
linktamer                                        # открыть GUI
```

В GUI: страница **Браузеры** — включите нужные; страница **Правила → «+»** — создайте первое
правило, например тип «домен», шаблон `youtube.com`, браузер — Firefox. Перетащите правила
вверх/вниз для приоритета. Проверить правило без открытия браузера:

```bash
linktamer test https://www.youtube.com/watch?v=x # какое правило сработает
linktamer test --launch https://youtu.be/x       # …и реально открыть
linktamer status                                 # краткая сводка
```

## Правила

Правило = *условия* (тип сопоставления + шаблон, опционально источник) → *действие*
(браузер, профиль, приватный режим, app-режим, дополнительные аргументы).

### Типы сопоставления

| Тип | Шаблон | Пример совпадения | Примечание |
|---|---|---|---|
| **подстрока** (`contains`) | любой текст | `docs.google` совпадёт с `https://docs.google.com/...` | регистронезависимо |
| **домен** (`domain`) | `example.com` | `example.com`, `www.example.com`, `a.b.example.com` | точное совпадение хоста или суффикс `.example.com` |
| **маска** (`wildcard`) | `*.foo.com/bar*` | URL целиком, `*` = любая последовательность, `?` = любой символ | сопоставляется со всем URL |
| **regex** | `^https://(www\.)?reddit\.com/r/games` | по `re.search`, игнор регистра | невалидный regex подсвечивается в GUI и никогда не матчится |

### Порядок и приоритет

Правила проверяются **сверху вниз**, срабатывает **первое** совпадение. Отключённые правила
переключателем пропускаются. В GUI порядок меняется перетаскиванием (drag&drop).

Совет: частные случаи (`open.spotify.com` → app-режим) ставьте выше общих (`spotify.com`).

### Поле «Источник»

Регулярное выражение, проверяемое по имени приложения-источника (например, `org.telegram.desktop`).
Пустое поле = «любой источник». Определение источника работает через
`org.freedesktop.portal.Desktop` / переменные окружения и поддерживается не всеми
порталами/приложениями — если источник не определился, правило с непустым полем
`source` не сработает (см. [Troubleshooting](#источник-не-определяется)).

### Действия правила

- **Браузер** — обязательное поле.
- **Профиль** — имя профиля из автоматически найденного списка (см. ниже).
- **Приватное окно** — добавить `--private-window` (Firefox-семейство) или `--incognito` (Chromium-семейство).
- **App-режим** — `--app=<URL>` вместо обычной вкладки (только Chromium-семейство; для Firefox можно задать `args` вручную).
- **Аргументы** — произвольные дополнительные флаги запуска (например, `--new-window`).

## Браузеры

### Автоопределение

LinkTamer сканирует:

- `.desktop`-файлы из стандартных каталогов `$XDG_DATA_DIRS` (`/usr/share/applications`, `~/.local/share/applications`, …);
- исполняемые файлы в `PATH` (`firefox`, `google-chrome-stable`, `brave`, …);
- **Flatpak**: приложения из `flatpak list --app --columns=application,name`.

Каждому браузеру сопоставляется семейство (`firefox` / `chromium` / `other`) — от него зависят
формат профилей и флаги приватного режима. Найденные, но не включённые в список браузеры
видны в GUI на странице **Браузеры** (галочки).

### Ручное добавление и скрытие

Если браузер не определился (например, экзотическая сборка), в GUI: **Браузеры → «Добавить вручную»** —
имя, команда запуска, необязательные постоянные аргументы. Лишние записи можно скрыть
(`hidden` в конфиге) — они останутся определены, но не будут показываться в picker и списке правил.

### Профили

Список профилей читается на лету:

- **Firefox-семейство**: `~/.mozilla/firefox*/profiles.ini` (а также `.librewolf`, `.floorp`, `.zen`, `.waterfox`, `.mullvad-browser`, IceCat). Значение для запуска: `-P <имя>`.
- **Chromium-семейство**: `~/.config/<dir>/Local State` (profile → name). Flatpak-версии читаются из `~/.var/app/<app-id>/…`. Значение: `--profile-directory=<имя>`.

В правиле выбирается профиль из выпадающего списка конкретного браузера. Если у браузера
нет профилей (семейство `other`), поле недоступно.

### Приватный режим

Флаг подбирается по семейству: Firefox → `--private-window`, Chromium → `--incognito`.
Включается галочкой в правиле или настройкой браузера по умолчанию.

### App-режим

Только для Chromium-семейства: ссылка открывается как приложение (`--app=URL`) — без вкладок
и адресной строки. Удобно для Spotify, WhatsApp Web, Telegram Web, почтовых клиентов.
В конфиге правила это флаг `app_mode: true`.

## Окно выбора (picker)

Если ни одно правило не совпало и задана настройка `ask_when_no_match: true`, появляется
окно со списком браузеров:

- клик по браузеру открывает ссылку в нём;
- флажок **«запомнить для домена»** создаёт новое `domain`-правило с выбранным браузером;
- `picker_timeout` (секунды) — автовыбор браузера по умолчанию/фолбэка по истечении; `0` — ждать вечно;
- Esc / закрытие окна = ничего не открывать.

## Настройки

Страница **Настройки** (или ключ `settings` в `config.json`):

| Ключ | Значения | Описание |
|---|---|---|
| `theme` | `system` / `dark` / `light` | тема оформления libadwaita |
| `fallback_browser` | id браузера или `""` | что открывать, когда правил нет |
| `ask_when_no_match` | bool | показывать picker вместо фолбэка |
| `picker_timeout` | int, сек | таймаут picker (0 = без таймаута) |
| `picker_remember` | bool | показывать флажок «запомнить домен» |
| `source_detection` | bool | определять приложение-источник ссылки |
| `log_enabled` | bool | писать журнал открытий |
| `extra_schemes` | список строк | доп. разрешённые схемы, напр. `["mailto"]` |

Правило безопасности: без явного разрешения открываются только `http`/`https`;
остальные схемы (в т.ч. потенциально опасные вроде `file:`) блокируются.

## CLI

```text
linktamer [команда]

open URL…            открыть ссылку(и) через маршрутизатор
                     (шорткат: linktamer https://… == linktamer open https://…)
gui                  окно настроек (по умолчанию, если команда не указана)
list                 список определённых браузеров (id, имя, источник, команда)
test URL [--launch]  показать, какое правило/браузер сработают; --launch — открыть реально
set-default          сделать LinkTamer обработчиком http/https (сохраняет прежний дефолт)
restore-default      вернуть прежний браузер по умолчанию
status               краткий статус: дефолтный обработчик, число правил/браузеров
doctor               диагностика: gi/GTK4/Adw, xdg-utils, .desktop, роль обработчика
--version            версия
```

Полезные выходы: `test` печатает разбор (какое правило, какой тип сопоставления, итоговая
команда запуска) — лучший способ отладить регулярку перед сохранением.

## Файлы конфигурации и журнал

| Файл | Путь |
|---|---|
| Конфиг | `~/.config/linktamer/config.json` |
| Журнал | `~/.local/state/linktamer/linktamer.log` |
| .desktop (система) | `/usr/share/applications/dev.linktamer.desktop` или `~/.local/share/applications/` |
| Иконка | `…/icons/hicolor/scalable/apps/dev.linktamer.svg` |

Конфиг — обычный JSON: правила (`rules[]`), настройки (`settings`), ручные браузеры
(`browsers.custom[]`), скрытые (`browsers.hidden[]`), запомненный прежний дефолт
(`previous_default`). Формат версионирован (`version: 1`), повреждённый файл не теряется —
переименовывается в `config.json.bad`, создаётся новый. Бэкап одним файлом:

```bash
cp ~/.config/linktamer/config.json config-backup.json
```

Журнал пишется построчно: ISO-время, URL, источник, правило, браузер. Для просмотра:
`tail -f ~/.local/state/linktamer/linktamer.log`.

## Интеграция с окружением рабочего стола

- LinkTamer — обычное GTK4-приложение (`Gio.Application`, app id `dev.linktamer`),
  участвует в GNOME shell integration, получает URL через `glib-openuri`/`xdg-open`.
- Запуск из терминала: `xdg-open https://example.com` попадёт в LinkTamer, если он назначен
  обработчиком схемы.
- Autostart не требуется: приложение стартует лениво по клику на ссылку и завершается
  после открытия (GUI живёт, пока открыто окно).
- Wayland и X11 поддерживаются одинаково; для определения источника желателен
  `xdg-desktop-portal` соответствующий вашему DE.

## Частые проблемы (Troubleshooting)

### Ссылки не открываются вообще
- Проверьте: `linktamer status` и `xdg-settings get default-url-scheme-handler https`
  должно вернуть `dev.linktamer.desktop`. Если нет — `linktamer set-default`.
- У некоторых DE (KDE Plasma) дефолтный браузер задаётся отдельно: *Параметры системы →
  Приложения по умолчанию → Веб-браузер*.

### Источник не определяется
Сообщение вида «при открытии ссылок через xdg-desktop-portal приложение-источник может не
определяться» — ограничение порталов/приложений-источников, а не LinkTamer. Правила с пустым
полем `source` работают всегда; поля с источником просто молча не совпадают. Можно попробовать
включить `source_detection` и проверить, что установлен ваш портал
(`xdg-desktop-portal-gtk/-gtk4/-kde/-gnome`…).

### Locale not supported by C library
Предупреждение GTK о нелокализованном окружении (часто при запуске из systemd-user/portal).
Не влияет на работу. Чтобы убрать — сгенерируйте локаль, например:

```bash
sudo sed -i 's/^# *ru_RU.UTF-8/ru_RU.UTF-8/' /etc/locale.gen && sudo locale-gen
localectl set-locale LANG=ru_RU.UTF-8
```

### Ошибка `WindowTitle ... doesn't support property 'description'`
Встречалась в ранних сборках на старых версиях libadwaita (свойство называется `subtitle`).
Исправлено в текущем коде: убедитесь, что собираете свежие исходники
(`makepkg -si --cleanbuild --rmdeps`), либо обновите `libadwaita`.

### Flatpak-браузер не запускается
Проверьте `linktamer list`: у flatpak-браузеров команда запуска —
`flatpak run <app-id> …`. Если приложение установлено system-wide, а не per-user, путь
сканируется из `/var/lib/flatpak` — добавьте браузер вручную при необходимости.

### Нужно полностью удалить
```bash
sudo pacman -Rns linktamer          # пакет
rm -rf ~/.config/linktamer ~/.local/state/linktamer   # конфиг и журнал (по желанию)
linktamer restore-default           # СДЕЛАЙТЕ ЭТО ДО удаления пакета!
```

## Разработка

```bash
git clone … && cd linktamer
python -m venv .venv && . .venv/bin/activate
pip install -e . pytest

pytest -q tests/            # юнит-тесты ядра (GTK не нужен)
python -m linktamer gui     # GUI прямо из чекаута
python -m linktamer doctor
```

Структура:

```text
linktamer/
├── cli.py          точка входа CLI (open/gui/list/test/status/doctor/set-default/…)
├── config.py       загрузка/сохранение/валидация config.json, пути XDG
├── rules.py        модель правил: contains/domain/wildcard/regex + source
├── router.py       применение правил, сборка argv запуска, whitelist схем, журнал
├── detect.py       определение браузеров (.desktop, PATH, flatpak)
├── profiles.py     профили firefox/chromium-семейств, incl. Flatpak-пути
├── desktop.py      роль обработчика http/https (set/restore/is_default)
├── source.py       определение приложения-источника ссылки
├── log.py          журнал открытий
└── ui/             GTK4 + libadwaita (импортируется лениво!)
    ├── app.py          Adw.Application, главное окно, страницы
    ├── rules_page.py   список правил, drag&drop, вкл/выкл
    ├── rule_dialog.py  диалог создания/редактирования правила
    ├── browsers_page.py включение/скрытие/ручной ввод браузеров
    ├── settings_page.py тема, фолбэк, picker, схемы
    ├── picker.py       окно выбора браузера
    └── common.py       общие виджеты/помощники
packaging/          PKGBUILD + linktamer.in (обёртка) + linktamer.install
assets/             dev.linktamer.desktop
tests/              pytest-тесты ядра (rules, desktop, urls)
Makefile            install / uninstall / test (в ~/.local)
```

Ядро (`cli/config/rules/router/detect/profiles/desktop/source/log`) не зависит от GTK —
можно использовать headless. Тесты гоняются без рабочего стола.

Сборка пакета для себя: правки в `packaging/PKGBUILD` → `makepkg -si`.

## Архитектура (как это работает)

```
клик по ссылке
   │  xdg-open / portal  →  схема http(s)
   ▼
dev.linktamer.desktop  →  linktamer open <url>
   │
   ├─ normalize_url(url)            ← проверка схемы (whitelist), канонизация
   ├─ source.detect()               ← кто прислал ссылку (best-effort)
   ├─ find_rule(cfg, url, source)   ← первое совпадающее правило сверху вниз
   │     ├─ есть правило → браузер/профиль/flags из правила
   │     └─ нет → fallback_browser | picker (ask_when_no_match)
   ├─ build_launch_argv(...)        ← argv браузера + profile + private/app + args
   └─ subprocess.Popen(argv)        ← БЕЗ shell=True; запись в журнал
```

## Лицензия

MIT — см. [LICENSE](LICENSE). История изменений: [CHANGELOG.md](CHANGELOG.md).
