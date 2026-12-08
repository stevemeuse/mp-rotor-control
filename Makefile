# Single install recipe shared by the Debian (debian/rules) and RPM (mp-rotor-control.spec) builds.
#   make install DESTDIR=/tmp/stage PREFIX=/usr
NAME     := mp-rotor-control
VERSION  := $(shell sed -n 's/^__version__ = "\(.*\)"/\1/p' rotor_control/__init__.py)
PREFIX   ?= /usr/local
DESTDIR  ?=
PYTHON   ?= /usr/bin/python3
APPDIR    = $(PREFIX)/share/$(NAME)
DISTFILES = Makefile README.md LICENSE $(NAME) $(NAME).spec rotor_control tests maps docs data debian

.PHONY: all install uninstall test dist deb rpm clean

all:
	@:

install:
	install -d $(DESTDIR)$(APPDIR)/rotor_control $(DESTDIR)$(APPDIR)/maps/overlays $(DESTDIR)$(APPDIR)/docs \
	           $(DESTDIR)$(APPDIR)/data $(DESTDIR)$(PREFIX)/bin $(DESTDIR)$(PREFIX)/share/applications \
	           $(DESTDIR)$(PREFIX)/share/icons/hicolor/scalable/apps $(DESTDIR)$(PREFIX)/share/metainfo \
	           $(DESTDIR)$(PREFIX)/share/man/man1
	install -m 644 rotor_control/*.py $(DESTDIR)$(APPDIR)/rotor_control/
	install -m 644 maps/*.geojson maps/*.jpg maps/*.title $(DESTDIR)$(APPDIR)/maps/
	install -m 644 maps/overlays/*.geojson $(DESTDIR)$(APPDIR)/maps/overlays/
	install -m 644 docs/USER_GUIDE.md $(DESTDIR)$(APPDIR)/docs/
	install -m 644 data/$(NAME).svg $(DESTDIR)$(APPDIR)/data/
	install -m 644 data/$(NAME).svg $(DESTDIR)$(PREFIX)/share/icons/hicolor/scalable/apps/
	install -m 644 data/$(NAME).desktop $(DESTDIR)$(PREFIX)/share/applications/
	install -m 644 data/$(NAME).metainfo.xml $(DESTDIR)$(PREFIX)/share/metainfo/
	install -m 644 data/$(NAME).1 $(DESTDIR)$(PREFIX)/share/man/man1/
	sed -e 's|@PYTHON@|$(PYTHON)|' -e 's|@APPDIR@|$(APPDIR)|' data/launcher.in > $(DESTDIR)$(PREFIX)/bin/$(NAME)
	chmod 755 $(DESTDIR)$(PREFIX)/bin/$(NAME)

uninstall:
	rm -rf $(DESTDIR)$(APPDIR)
	rm -f $(DESTDIR)$(PREFIX)/bin/$(NAME) $(DESTDIR)$(PREFIX)/share/applications/$(NAME).desktop \
	      $(DESTDIR)$(PREFIX)/share/icons/hicolor/scalable/apps/$(NAME).svg \
	      $(DESTDIR)$(PREFIX)/share/metainfo/$(NAME).metainfo.xml $(DESTDIR)$(PREFIX)/share/man/man1/$(NAME).1

test:
	QT_QPA_PLATFORM=offscreen $(PYTHON) -m unittest discover -s tests -t . -v

# Source tarball (also usable directly with: rpmbuild -tb mp-rotor-control-X.Y.Z.tar.gz)
dist: clean
	tar czf ../$(NAME)-$(VERSION).tar.gz --transform 's,^,$(NAME)-$(VERSION)/,' $(DISTFILES)
	@echo "Wrote ../$(NAME)-$(VERSION).tar.gz"

deb:
	dpkg-buildpackage -us -uc -b
	@echo "Package written to the parent directory (../$(NAME)_$(VERSION)_all.deb)"

rpm: dist
	rpmbuild $(RPMBUILD_FLAGS) -tb ../$(NAME)-$(VERSION).tar.gz

clean:
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
