# Compiling Kathara for Linux (PKG) and Deploying on AUR

1. Check the Kathara version number in `src/Kathara/version.py`. The `Makefile` does not hold the version: pass the same one to `make` as `VERSION=x.y.z`.
2. Export the private SSH key authorized on your [AUR](https://aur.archlinux.org/) account, e.g. `export AUR_KEY="$(cat ~/.ssh/aur_key)"`.
3. Run `make allRemote VERSION=x.y.z AUR_NAME=<aur-username> AUR_EMAIL=<email>`. This will:
    1. Create a proper Docker image for the build environment
    2. Run a Docker container with the image built above.
    3. Pack the source code and all its dependencies.
    4. Push the new version on AUR using the key in `AUR_KEY` (nothing is pushed if AUR already has this version).
    5. Automatically remove the Docker container.

# Compiling Kathara for Linux (PKG) locally

1. Check the Kathara version number in `src/Kathara/version.py`. The `Makefile` does not hold the version: pass the same one to `make` as `VERSION=x.y.z`.
2. Run `make all VERSION=x.y.z`. This will:
    1. Create a proper Docker image for the build environment
    2. Run a Docker container with the image built above.
    3. Compile Kathara into a binary.
    4. Create a `.pkg` package.
    5. Automatically remove the Docker container.
3. Output file is located in the `Output` directory.

# Changelog

To see the package changelog before building, run `make changelog VERSION=x.y.z`.
If `CHANGELOG.md` has no section for `x.y.z` yet, a "Development build" entry is added on top.
