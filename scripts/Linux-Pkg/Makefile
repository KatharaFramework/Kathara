#!/usr/bin/make -f

VERSION?=__KATHARA_VERSION__
PACKAGE_VERSION=1
AUR_NAME?=user
AUR_EMAIL?=contact@kathara.org
CHANGELOG_MD?=../../CHANGELOG.md

.PHONY: all allRemote changelog clean docker-build-image docker-build-local docker-build-remote build-local build-remote

all: clean docker-build-image docker-build-local

allRemote: clean docker-build-image docker-build-remote

docker-build-local: docker-build-image
	mkdir -p Output
	docker run -v `pwd`:/home/builduser/kathara:ro -v `pwd`/Output:/home/builduser/output \
			   -v `pwd`/../../CHANGELOG.md:/home/builduser/CHANGELOG.md:ro \
			   -v `pwd`/../..:/home/builduser/kathara-source/Kathara-$(VERSION):ro  \
			   -e VERSION="$(VERSION)" kathara/linux-build-pkg /usr/bin/su -c \
		"chown builduser:builduser /home/builduser/output && \
		su -c 'make -f /home/builduser/kathara/Makefile build-local' builduser && \
		chown -R $(shell id -u):$(shell id -g) /home/builduser/output"

docker-build-remote: docker-build-image
	@docker run --rm -v `pwd`:/home/builduser/kathara:ro -v `pwd`/../../CHANGELOG.md:/home/builduser/CHANGELOG.md:ro -e VERSION="$(VERSION)" -e AUR_NAME="$(AUR_NAME)" -e AUR_EMAIL="$(AUR_EMAIL)" -e AUR_KEY kathara/linux-build-pkg /usr/bin/su -c \
		"make -f /home/builduser/kathara/Makefile build-remote" builduser

CHANGELOG_CMD = test -s $(CHANGELOG_MD) && \
	{ grep -q '^\#\# \[$(VERSION)\]' $(CHANGELOG_MD) || printf '\#\# [$(VERSION)] - %s\n- Development build\n' "$$(date -u +%F)"; cat $(CHANGELOG_MD); } \
	| awk ' \
		/^\#\# \[[0-9]/ { if (n++) print ""; print $$4 " Kathara Team <contact@kathara.org>\n\n* Release v" substr($$2, 2, length($$2) - 2); next }; \
		/^- / && n { print "    * " substr($$0, 3) }'

changelog:
	@$(CHANGELOG_CMD)

docker-build-image:
	cd Docker-Linux-Build && docker build -t kathara/linux-build-pkg .

# Runs inside the container, where CHANGELOG.md is mounted at /home/builduser/CHANGELOG.md.
prepare-files: CHANGELOG_MD=/home/builduser/CHANGELOG.md
prepare-files:
	cp -r /home/builduser/kathara/pkginfo/* /home/builduser/build
	$(CHANGELOG_CMD) > /home/builduser/build/kathara.changelog
	sed -i -e 's/__VERSION__/$(VERSION)/g' /home/builduser/build/PKGBUILD
	sed -i -e 's/__PACKAGE_VERSION__/$(PACKAGE_VERSION)/g' /home/builduser/build/PKGBUILD

build-local: prepare-files
	mkdir -p /home/builduser/build/src/
	cp -r /home/builduser/kathara-source/Kathara-$(VERSION) /home/builduser/build/src
	tar -zcf /home/builduser/build/kathara-$(VERSION).tar.gz /home/builduser/build/src/Kathara-$(VERSION)
	sed -i -e 's/__SOURCE__/"kathara-$(VERSION).tar.gz"/g' /home/builduser/build/PKGBUILD
	makepkg
	mv kathara*.pkg.tar.zst /home/builduser/output/

build-remote: prepare-files
	sed -i -e 's/__SOURCE__/"https:\/\/github.com\/KatharaFramework\/Kathara\/archive\/refs\/tags\/\$$\pkgver.tar.gz"/g' /home/builduser/build/PKGBUILD
	mkdir -p -m 700 /home/builduser/.ssh
	printf '%s\n' "$$AUR_KEY" > /home/builduser/.ssh/aur && chmod 600 /home/builduser/.ssh/aur
	printf 'Host aur.archlinux.org\n  User aur\n  IdentityFile ~/.ssh/aur\n  IdentitiesOnly yes\n' > /home/builduser/.ssh/config
	ssh-keyscan aur.archlinux.org > /home/builduser/.ssh/known_hosts
	cd .. && git clone ssh://aur@aur.archlinux.org/kathara kathara-aur
	cd ../kathara-aur && git checkout master
	git config --global user.name "$(AUR_NAME)"
	git config --global user.email "$(AUR_EMAIL)"
	cp -r /home/builduser/build/* ../kathara-aur/
	cd ../kathara-aur && makepkg --printsrcinfo > .SRCINFO
	cd ../kathara-aur && git add .
	cd ../kathara-aur && if git diff --cached --quiet; then \
		echo "AUR package already at v$(VERSION)-$(PACKAGE_VERSION), nothing to push"; \
	else \
		git commit -m "Bump to v$(VERSION)-$(PACKAGE_VERSION)" && git push; \
	fi

clean:
	if [ -d Output ]; then \
		rm -rf Output; \
	fi	