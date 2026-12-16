#!/usr/bin/make -f

VERSION?=__KATHARA_VERSION__
DEBIAN_PACKAGE_VERSION=1
OS?=ubuntu
# Newest Python available in the build image. debian/control and debian/rules are written for the first one.
PYTHON_BIN=python$(firstword $(foreach v,3.15 3.14 3.13,$(if $(shell which python$(v)),$(v))))

CHANGELOG_CMD = test -s ../../CHANGELOG.md && \
	{ grep -q '^\#\# \[$(VERSION)\]' ../../CHANGELOG.md || printf '\#\# [$(VERSION)] - %s\n- Development build\n' "$$(date -u +%F)"; cat ../../CHANGELOG.md; } \
	| LC_ALL=C awk -v rev="$(DEBIAN_PACKAGE_VERSION)" -v distro="$(distro)" ' \
		function sign() { if (n) print "\n -- Kathara Team <contact@kathara.org>  " when "\n" }; \
		/^\#\# \[[0-9]/ { sign(); n++; cmd = "date -u -R -d " $$4; cmd | getline when; close(cmd); \
			print "kathara (" substr($$2, 2, length($$2) - 2) "-" rev distro ") " distro "; urgency=low\n"; next }; \
		/^- / && n { print "  * " substr($$0, 3) }; \
		END { sign() }'

.PHONY: changelog docker-build-image prepare-deb-source unpack-deb-source clean-output-folder copy-debian-folder build-man build-deb-unsigned clean venv autocompletion


docker-unsigned_%: clean docker-build-image_%
	docker run --rm -v `pwd`/../../:/opt/kathara -e VERSION="$(VERSION)" $(SET_ARCH) kathara/linux-build-deb:$* /bin/bash -c \
		"cp -a /opt/kathara /tmp/kathara && \
		 cd /tmp/kathara/scripts/Linux-Deb && \
		 make prepare-deb-source build-deb-unsigned distro=$* && \
		 mkdir -p /opt/kathara/scripts/Linux-Deb/Output && \
		 cp Output/*.deb /opt/kathara/scripts/Linux-Deb/Output/ && \
		 { chown -R $(shell id -u):$(shell id -g) /opt/kathara/scripts/Linux-Deb/Output || true; }"

docker-build-image_%:
	cd Docker-Linux-Build && cp Dockerfile_template Dockerfile
	cd Docker-Linux-Build && sed -i -e "1s|__DISTRO__|$*|g" Dockerfile
	if [ $* = "bookworm" ] ; then \
		cd Docker-Linux-Build && sed -i -e "s|__DISTRO__|jammy|g" Dockerfile; \
	elif [ $* = "trixie" ] ; then \
		cd Docker-Linux-Build && sed -i -e "s|__DISTRO__|noble|g" Dockerfile; \
	else \
		cd Docker-Linux-Build && sed -i -e "s|__DISTRO__|$*|g" Dockerfile; \
	fi
	cd Docker-Linux-Build && sed -i -e "s|__OS__|$(OS)|g" Dockerfile
	cd Docker-Linux-Build && docker build $(SET_ARCH) -t kathara/linux-build-deb:$* .
	cd Docker-Linux-Build && rm Dockerfile

prepare-deb-source:
	mkdir Output
	cp -r ../../src Output/kathara-$(VERSION)
	cp ../common/* Output/kathara-$(VERSION)/
	cd Output; tar -zcf kathara_$(VERSION).orig.tar.gz kathara-$(VERSION)

unpack-deb-source:
	cd Output; tar -xvf kathara_$(VERSION).orig.tar.gz

clean-output-folder:
	rm -rf Output/kathara-$(VERSION)
	rm -rf Output/kathara_$(VERSION)-$(DEBIAN_PACKAGE_VERSION)$(distro).debian.tar.xz
	rm -rf Output/kathara_$(VERSION)-$(DEBIAN_PACKAGE_VERSION)$(distro).dsc
	rm -rf Output/kathara_$(VERSION)-$(DEBIAN_PACKAGE_VERSION)$(distro)_source.build
	rm -rf Output/kathara_$(VERSION)-$(DEBIAN_PACKAGE_VERSION)$(distro)_source.buildinfo
	rm -rf Output/kathara_$(VERSION)-$(DEBIAN_PACKAGE_VERSION)$(distro)_source.changes

copy-debian-folder:
	cp -r debian Output/kathara-$(VERSION)/
	sed -i -E 's/python3\.15(-dev|-venv)? \(>= 3\.15\.0\)/$(PYTHON_BIN)\1 (>= $(PYTHON_BIN:python%=%).0)/; s/python3\.15/$(PYTHON_BIN)/g' Output/kathara-$(VERSION)/debian/control Output/kathara-$(VERSION)/debian/rules
	$(CHANGELOG_CMD) > Output/kathara-$(VERSION)/debian/changelog

changelog:
	@$(CHANGELOG_CMD)

venv:
	$(PYTHON_BIN) -m venv /root/py-build-env

build-man: copy-debian-folder
	cd ../../docs && make roff-build
	cp -r ../../docs/Roff Output/kathara-$(VERSION)/debian/manpages
	cd ../../docs && make cleanall
	ls Output/kathara-$(VERSION)/debian/manpages/ | awk '{print "debian/manpages/"$$0}' > Output/kathara-$(VERSION)/debian/kathara.manpages

autocompletion:
	/root/py-build-env/bin/pip install --upgrade "setuptools<81.0.0"
	/root/py-build-env/bin/pip install -r ../autocompletion/requirements.txt
	/root/py-build-env/bin/python3 ../autocompletion/generate_autocompletion.py Output/kathara-$(VERSION)/debian/kathara.bash-completion

build-deb-unsigned: venv build-man autocompletion
	cd Output/kathara-$(VERSION); debuild -us -uc

clean:
	if [ -d Output ]; then \
		rm -rf Output; \
	fi
