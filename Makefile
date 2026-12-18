PREFIX  ?= $(HOME)/.local
LIBDIR  := $(PREFIX)/lib/linktamer
BINDIR  := $(PREFIX)/bin
APPDIR  := $(PREFIX)/share/applications
ICONDIR := $(PREFIX)/share/icons/hicolor/scalable/apps

.PHONY: install uninstall test

install:
	install -d "$(LIBDIR)" "$(BINDIR)" "$(APPDIR)" "$(ICONDIR)"
	rm -rf "$(LIBDIR)/linktamer"
	cp -r linktamer "$(LIBDIR)/"
	find "$(LIBDIR)" -name '__pycache__' -type d -exec rm -rf {} +
	sed 's|@LIBDIR@|$(LIBDIR)|g' packaging/linktamer.in > "$(BINDIR)/linktamer"
	chmod +x "$(BINDIR)/linktamer"
	install -m644 assets/dev.linktamer.desktop "$(APPDIR)/dev.linktamer.desktop"
	install -m644 linktamer/data/icons/hicolor/scalable/apps/dev.linktamer.svg "$(ICONDIR)/dev.linktamer.svg"
	-update-desktop-database "$(APPDIR)" 2>/dev/null
	@echo ""
	@echo "Готово! Далее: linktamer set-default && linktamer"

uninstall:
	rm -rf "$(LIBDIR)" "$(BINDIR)/linktamer"
	rm -f "$(APPDIR)/dev.linktamer.desktop" "$(ICONDIR)/dev.linktamer.svg"
	-update-desktop-database "$(APPDIR)" 2>/dev/null

test:
	python -m pytest -q
