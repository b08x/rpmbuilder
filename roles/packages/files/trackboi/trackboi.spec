# =============================================================================
# trackboi — prebuilt Electron-41 desktop bundle (GUI app + CLI + MCP server)
# =============================================================================
#
# PACKAGING MODEL
#   The Electron bundle is built OUTSIDE mock on the designated build host
#   (bun + electron-builder -> linux-unpacked) and consumed here as a prebuilt
#   payload archive (Source1). This spec performs no compilation: the prep
#   section unpacks, install places the tree under /opt/trackboi, the check
#   section validates the desktop entry. The prebuilt payload is x86_64 only,
#   hence ExclusiveArch. This is a COPR-hosted, prebuilt-bundle package; it
#   is not destined for Fedora proper.
#
# BUNDLED LIBRARIES — INTENTIONAL VENDORING (rpmlint waiver)
#   /opt/trackboi deliberately vendors the complete Electron/Chromium
#   runtime and all bundled JavaScript dependencies, the standard model for
#   Electron-style apps (the runtime cannot usefully be linked against
#   system libraries). rpmlint findings caused by this bundling —
#   shared-library provides/requires under /opt, "library-without-
#   dependency"-style binaryinfo findings, ELF files without build IDs,
#   vendored .so/.pak/.bin files — are INTENTIONAL and explicitly waived
#   for this package. See THIRD-PARTY-LICENSES (Source3) for the license
#   inventory of the bundled components.
#
# SANDBOX DECISION — NO SETUID HELPER
#   Chromium's Linux sandbox supports two modes: the SUID helper
#   (chrome-sandbox) or the unprivileged namespace sandbox. We DO NOT ship
#   chrome-sandbox. Rationale:
#     * Fedora 44, AlmaLinux 10 and Rocky Linux 10 all ship 6.x kernels
#       with unprivileged user namespaces enabled by default; Electron 41
#       transparently uses the namespace sandbox when the SUID helper is
#       absent. This matches how distribution Chromium builds sandbox.
#     * Shipping a root-owned setuid-root binary inside a third-party,
#       unverifiable prebuilt bundle is a strictly larger security exposure
#       than relying on kernel namespaces.
#     * Users who disable unprivileged user namespaces can still run the
#       bundle with `trackboi --no-sandbox`.
#   Upstream ships chrome-sandbox inside the payload; it is removed during
#   install, so no setuid-related binaryinfo findings can arise.
#
# ICONS
#   The payload carries a single raster icon (512x512, at
#   resources/assets/trackboi.png). That PNG is installed at
#   hicolor/512x512/apps/ and the vector trackboi.svg from Source0 at
#   hicolor/scalable/apps/ — icon themes scale from these two entries for
#   every other size. Downscaling in-script would require ImageMagick/
#   librsvg BuildRequires outside the verified dependency map, so it is
#   avoided.
#
# SCRIPTLETS — NONE ON PURPOSE
#   Icon-cache and desktop-database refreshes are handled by the
#   transfiletriggerin triggers already shipped by hicolor-icon-theme and
#   desktop-file-utils on all three targets. No per-package scriptlets.
#   Upstream's deb/rpm-oriented after-install.sh (update-alternatives) is
#   intentionally dropped: the package-owned /usr/bin/trackboi symlink
#   below replaces it.
# =============================================================================

# --- prebuilt-bundle mechanics: no debuginfo, no strip, tolerate missing IDs
%global debug_package %{nil}
%global _missing_build_ids_terminate_build 0
%global _build_id_links none
%global __strip /bin/true

# --- the bundle is self-contained: do not derive Requires/Provides from ELF
#     scanning under /opt/trackboi. Runtime deps are the explicit verified
#     list below (dep map, Phase 2); bundled .so files must not surface as
#     package capabilities.
%global __requires_exclude_from ^/opt/trackboi/.*$
%global __provides_exclude_from ^/opt/trackboi/.*$

Name:           trackboi
Version:        0.3.1
Release:        1%{?dist}
Summary:        A local-first Kanban desktop app with an MCP server

License:        MIT
URL:            https://github.com/bumpcore/trackboi
Source0:        https://github.com/bumpcore/trackboi/archive/refs/tags/v%{version}.tar.gz#/%{name}-%{version}.tar.gz
# Prebuilt electron-builder linux-unpacked payload (built outside mock on
# the build host; single top-level dir: trackboi-payload-0.3.1-linux-x64/).
Source1:        %{name}-payload-%{version}-linux-x64.tar.gz
# Packager-authored desktop entry (staged beside the spec).
Source2:        %{name}.desktop
# Packager-authored third-party license notice (staged beside the spec).
Source3:        THIRD-PARTY-LICENSES

ExclusiveArch:  x86_64

# --- runtime: verified dependency map (Phase 2) — distro-agnostic names that
#     resolve in both Fedora 44 and EL10 repositories.
Requires:       bash, gtk3, nss, alsa-lib, at-spi2-core, atk, cups-libs
Requires:       mesa-libgbm, mesa-libGL, mesa-libEGL, libdrm, libxkbcommon
Requires:       libXScrnSaver, libXcomposite, libXdamage, libXrandr
Requires:       libXext, libXfixes, libXi, libXtst, libXrender
Requires:       dbus-libs, systemd-libs
Requires:       libwayland-client, libwayland-server
Requires:       expat, hicolor-icon-theme
Recommends:     git >= 2.40, which, xdg-utils, avahi-libs

BuildRequires:  desktop-file-utils

%description
trackboi is a local-first Kanban desktop app with an MCP server. The desktop
app renders Markdown-backed boards; the same bundle also provides a CLI and a
Model Context Protocol (MCP) server for AI-assisted board manipulation.

This package ships the prebuilt Electron-41 application bundle under
/opt/trackboi. The Electron/Chromium runtime and all JavaScript dependencies
are intentionally bundled (vendored) inside that tree, per the standard
Electron packaging model; their licenses are inventoried in the installed
THIRD-PARTY-LICENSES file. Linux sandboxing relies on unprivileged user
namespaces; the setuid chrome-sandbox helper is not shipped.

%prep
# NOTE: -q is not accepted by this rpm's autosetup macro; verbose is fine.
%autosetup -a 1
# Stage packager-authored files from SOURCES into the build dir so that the
# license directive in the file list below can find them.
cp -p %{SOURCE2} %{SOURCE3} .
# Fail fast if the payload layout ever changes upstream (alternative layouts,
# e.g. a bare 'linux-unpacked/' top dir, must NOT be silently tolerated).
test -d %{name}-payload-%{version}-linux-x64

%build
# Nothing to build: the Electron-41 bundle is a prebuilt payload (Source1).
# Prep and install unpack and place it; no compilation happens in the
# chroot. An empty-but-commented build section is intentional — see header.

%install
PAYLOAD=%{_builddir}/%{name}-%{version}/%{name}-payload-%{version}-linux-x64

# --- prebuilt bundle tree under /opt/trackboi
install -d %{buildroot}/opt/%{name}
cp -a "$PAYLOAD"/. %{buildroot}/opt/%{name}/

# SANDBOX DECISION (see header): do not ship the setuid chrome-sandbox
# helper; the Electron namespace sandbox (unprivileged user namespaces) is
# used instead.
rm -f %{buildroot}/opt/%{name}/chrome-sandbox

# --- /usr/bin/trackboi -> the bundled upstream CLI wrapper. The upstream
#     bin/trackboi wrapper ships in the payload as extraResources
#     (resources/bin/trackboi): it resolves its own symlink location, finds
#     the bundle's Electron binary, and preserves ELECTRON_RUN_AS_NODE
#     handling for the mcp/install/help subcommands. Desktop startup runs
#     dist-node/electron/main.cjs; CLI subcommands run dist-node/cli/main.cjs.
#     A symlink keeps exactly one executable implementation (upstream's) on
#     the system and survives bundle-internal moves the same way upstream's
#     own deb/rpm builds do.
install -d %{buildroot}%{_bindir}
ln -s /opt/%{name}/resources/bin/%{name} %{buildroot}%{_bindir}/%{name}

# --- desktop entry (Source2, packager-authored)
install -D -m 0644 %{SOURCE2} \
    %{buildroot}%{_datadir}/applications/%{name}.desktop

# --- icons: 512x512 raster from the payload + scalable SVG from Source0
#     (see header note for why no other raster sizes are generated)
install -D -m 0644 "$PAYLOAD"/resources/assets/%{name}.png \
    %{buildroot}%{_datadir}/icons/hicolor/512x512/apps/%{name}.png
install -D -m 0644 trackboi.svg \
    %{buildroot}%{_datadir}/icons/hicolor/scalable/apps/%{name}.svg

%check
desktop-file-validate %{buildroot}%{_datadir}/applications/%{name}.desktop
# The /usr/bin entry must point at the wrapper inside the installed bundle.
test -x %{buildroot}/opt/%{name}/resources/bin/%{name}

%files
%doc README.md
%license LICENSE
%license THIRD-PARTY-LICENSES
%{_bindir}/%{name}
%{_datadir}/applications/%{name}.desktop
%{_datadir}/icons/hicolor/512x512/apps/%{name}.png
%{_datadir}/icons/hicolor/scalable/apps/%{name}.svg
# Intentional file-in-opt for a prebuilt third-party bundle (COPR-hosted
# package; Fedora proper discourages /opt). Dir + recursive contents.
/opt/%{name}

%changelog
* Wed Nov 04 2026 RPM Builder <rpm-builder@b08x.local> - 0.3.1-1
- Initial package for trackboi 0.3.1 (prebuilt Electron-41 desktop bundle)
- Installs the linux-unpacked bundle under /opt/trackboi (x86_64 only)
- /usr/bin/trackboi symlinks to the bundled upstream CLI wrapper; desktop,
  CLI, and ELECTRON_RUN_AS_NODE MCP subcommands preserved
- chrome-sandbox not shipped: sandboxing relies on unprivileged user
  namespaces (default-enabled on all target kernels); users with userns
  disabled can run with --no-sandbox
- THIRD-PARTY-LICENSES: inventory of the bundled Electron/Chromium runtime,
  JS dependencies, and SIL OFL 1.1 fonts
- Icons: 512x512 raster from the payload plus scalable SVG from Source0;
  icon-cache and desktop-database refreshes handled by the transfiletriggerin
  triggers in hicolor-icon-theme / desktop-file-utils (no scriptlets)
