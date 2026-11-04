# =============================================================================
# rubymine — prebuilt JetBrains RubyMine 2026.2.4 bundle (Ruby/Rails IDE)
# =============================================================================
#
# PACKAGING MODEL
#   The JetBrains distribution archive (Source0) is consumed as a prebuilt
#   payload: it is unpacked verbatim (upstream's own single top-level
#   directory RubyMine-2026.2.4 — %prep does NOT re-root it) and placed whole
#   under /opt/rubymine. This spec performs no compilation: the prep section
#   unpacks, the install section places the tree, the check section
#   validates the desktop entry and asserts payload invariants. The
#   prebuilt payload is x86_64 only, hence ExclusiveArch. This is a
#   COPR-hosted, prebuilt-bundle package; it is not destined for Fedora
#   proper.
#
# BUNDLED RUNTIMES — INTENTIONAL VENDORING (rpmlint waiver)
#   /opt/rubymine deliberately vendors the complete JetBrains Runtime
#   (JBR 25 — the IDE's own Java runtime, launcher-preferred: hence NO
#   system 'java' Requires), the JCEF/Chromium embedded browser together
#   with its own libEGL/libGLESv2/libvulkan/vk_swiftshader set (hence NO
#   system EGL/Vulkan Requires — the ONLY system GL soname in the verified
#   dependency map is libGL.so.1, served by libglvnd-glx and consumed by
#   skiko), async-profiler, JNA, pty4j, fsnotifier, restarter, and the
#   remote-dev-server self-contained compatibility libraries. rpmlint
#   findings caused by this bundling — shared-library provides/requires
#   under /opt, "library-without-dependency"-style binaryinfo findings,
#   ELF files without build IDs, vendored .so files, and rpath/runpath
#   entries left over from the JetBrains build system (including
#   Windows-style path fragments embedded in the launcher's runpath) —
#   are INTENTIONAL and explicitly waived for this package. Every bundled
#   component is inventoried in the payload's license/ tree (310 entries),
#   preserved in place under /opt/rubymine/license/ and exposed as
#   %license copies below.
#
# LICENSE PRESENTATION
#   The IDE payload itself is distributed under the JetBrains Tools User
#   Agreement (a proprietary EULA) for which no SPDX identifier exists.
#   Per the packaging-guidelines treatment of non-FOSS payloads the License
#   tag is the conventional 'Proprietary'; rpm's SPDX-enforcement of that
#   nonexistent identifier is therefore disabled for this spec
#   (%_validate_license 0). The bundled JBR is
#   GPL-2.0-with-Classpath-exception-2.0 under its own accompanying
#   OpenJDK-derived terms, inventoried with all other bundled components
#   in the payload's license/ tree (third-party-libraries.html/.json plus
#   per-component license files), which %license preserves.
#
# PRIVILEGED HELPERS — NONE SHIPPED, NONE EXPECTED
#   A JetBrains IDE bundle ships no setuid/setgid binaries (nothing in the
#   IDE needs elevated helpers; JCEF sandboxing, where exercised, relies on
#   unprivileged user namespaces, default-enabled on all three target
#   kernels). Rather than asserting this in prose only, %check fails the
#   build if any payload file is setuid/setgid, so the claim cannot
#   silently rot if upstream changes its layout.
#
# ICONS
#   The payload carries bin/rubymine.svg (vector) and bin/rubymine.png
#   (raster). The SVG installs at hicolor/scalable/apps/; the PNG installs
#   at the hicolor slot matching its actual IHDR dimensions, which
#   %install reads from the PNG header itself (upstream does not document
#   the raster size and hicolor requires the size-exact directory).
#   Generating additional raster sizes would need ImageMagick/librsvg
#   BuildRequires outside the verified dependency map, so it is avoided;
#   icon themes scale from these two entries to every other size.
#
# SCRIPTLETS — NONE ON PURPOSE
#   Icon-cache and desktop-database refreshes are handled by the
#   transfiletriggerin triggers already shipped by hicolor-icon-theme and
#   desktop-file-utils on all three targets (Fedora 44, AlmaLinux 10,
#   Rocky Linux 10). No per-package scriptlets.
# =============================================================================

# --- prebuilt-bundle mechanics: no debuginfo, no strip, tolerate missing IDs
%global debug_package %{nil}
%global _missing_build_ids_terminate_build 0
%global _build_id_links none
%global __strip /bin/true

# --- the bundle is self-contained: do not derive Requires/Provides from ELF
#     scanning under /opt/rubymine. Runtime deps are the explicit verified
#     list below (dep map, Phase 2); bundled .so files must not surface as
#     package capabilities or pull auto-generated dependencies.
#     (Literal paths: %{name} is not yet defined where %global evaluates.)
%global __requires_exclude_from ^/opt/rubymine/.*$
%global __provides_exclude_from ^/opt/rubymine/.*$

# --- 'Proprietary' (JetBrains Tools User Agreement) has no SPDX id; see
#     LICENSE PRESENTATION above.
%global _validate_license 0

Name:           rubymine
Version:        2026.2.4
Release:        1%{?dist}
Summary:        Intelligent Ruby and Rails IDE by JetBrains

License:        Proprietary
URL:            https://www.jetbrains.com/ruby/
# Upstream release archive; the URL basename (RubyMine-2026.2.4.tar.gz)
# already matches the staged file exactly, so NO local-name fragment
# (#/...) is used — fragments are only for URLs whose rendered basename
# differs from the staged local file (cf. the trackboi 'Bad file' Source0
# defect).
Source0:        https://download.jetbrains.com/ruby/RubyMine-%{version}.tar.gz
# Packager-authored desktop entry (staged beside the spec: the packages
# role syncs every regular file under files/rubymine/ flat into
# ~/rpmbuild/SOURCES on the builder).
Source1:        %{name}.desktop

ExclusiveArch:  x86_64

BuildRequires:  desktop-file-utils

# --- runtime: verified dependency map (Phase 2) — readelf DT_NEEDED on the
#     bundled ELF files plus strings for dlopen-only loads; package names
#     resolve identically in Fedora 44, AlmaLinux 10 and Rocky Linux 10.
#     Plain names (no %{?_isa}) deliberately, matching the trackboi
#     precedent: the payload is ExclusiveArch, and the Phase 2 map is
#     stated name-identical across all three target families.
#
# AWT/JCEF X11 toolkit stack (libX11.so.6, libXext.so.6, libXi.so.6,
# libXrender.so.1, libXtst.so.6, libXrandr.so.2, libXfixes.so.3,
# libXdamage.so.1, libXcomposite.so.1, libXinerama.so.1).
Requires:       libX11, libXext, libXi, libXrender, libXtst, libXrandr
Requires:       libXfixes, libXdamage, libXcomposite, libXinerama
# JBR font discovery + skiko text (libfontconfig.so.1, libfreetype.so.6);
# CEF NEEDED + Java printing (libcups.so.2); libjsound + libcef audio
# (libasound.so.2).
Requires:       freetype, fontconfig
Requires:       cups-libs
Requires:       alsa-lib
# skiko surface creation: the ONLY system GL soname in the map is
# libGL.so.1 — owned by libglvnd-glx, NOT mesa-libGL.
Requires:       libglvnd-glx
# CEF GBM allocation (libgbm.so.1), device discovery (libudev.so.1 via
# systemd-libs), launcher message-bus client (libdbus-1.so.3).
Requires:       mesa-libgbm, systemd-libs, dbus-libs
# CEF GLib/GObject/GIO, ATK/AT-SPI accessibility bridge (atk-bridge,
# libatspi.so.0) and the cairo/pango text stack.
Requires:       glib2, atk, at-spi2-atk, at-spi2-core, cairo, pango
# CEF expat + NSS crypto (libnspr4.so, libnss3.so, libnssutil3.so);
# zlib-ng-compat provides libz.so.1 on BOTH Fedora 44 and EL10 — plain
# 'zlib' must NOT be used.
Requires:       expat, nspr, nss, nss-util, zlib-ng-compat
# AWT Wayland backend (awt.toolkit.name=auto):
# libwayland-client.so.0, libwayland-cursor.so.0; XKB keymap
# (libxkbcommon.so.0); CEF's xcb transport (libxcb.so.1).
Requires:       libwayland-client, libwayland-cursor, libxkbcommon, libxcb
# launcher + skiko C++ runtime (libstdc++.so.6, libgcc_s.so.1).
Requires:       libstdc++, libgcc
# desktop icon installation target.
Requires:       hicolor-icon-theme

# Bundled on purpose — must NOT become Requires: the whole JBR 25 runtime
# (the launcher uses the bundled JBR first), JCEF's own
# libEGL/libGLESv2/libvulkan/vk_swiftshader (no system EGL or Vulkan
# dependency exists; skiko is the sole system-GL consumer via libGL.so.1
# above), async-profiler, JNA, pty4j, fsnotifier, restarter, and the
# remote-dev-server self-contained compatibility libraries. See the
# header vendoring waiver.

# --- soft dependencies: features degrade gracefully when absent.
# gtk3: AWT GTK look-and-feel (dlopen-only; unused on pure Wayland).
# git: the bundled VCS plugins shell out to system git.
# zenity + libnotify: launcher error-dialog / notification fallbacks.
# dbus: session bus for the launcher's desktop integration.
Recommends:      gtk3, git, zenity, libnotify, dbus

%description
RubyMine is JetBrains' intelligent IDE for Ruby and Rails: full-stack
editing, debugging, testing and refactoring for Ruby, Rails and the
surrounding web toolchain.

This package ships the official prebuilt JetBrains bundle under
/opt/rubymine. Per the standard JetBrains distribution model, the bundle
intentionally vendors its runtime internals — the JetBrains Runtime
(JBR 25) and the JCEF/Chromium embedded browser among them — inside that
tree; the complete third-party license inventory is preserved in the
payload's license/ directory (310 entries). This is a COPR-hosted
prebuilt-bundle package, not destined for Fedora proper.

%prep
# NOTE: -q is not accepted by this rpm's autosetup macro; verbose is fine.
# -n names upstream's own single top-level directory (the archive does not
# use the default %{name}-%{version} layout); the tree is NOT re-rooted.
%autosetup -n RubyMine-%{version}

%build
# Nothing to build: the JetBrains bundle is a prebuilt payload (Source0).
# Prep and install unpack and place it; no compilation happens in the
# chroot. An empty-but-commented build section is intentional — see header.

%install
PAYLOAD=%{_builddir}/RubyMine-%{version}

# --- prebuilt bundle tree under /opt/rubymine
install -d %{buildroot}/opt/%{name}
cp -a "$PAYLOAD"/. %{buildroot}/opt/%{name}/

# --- /usr/bin/rubymine -> the bundled launcher (bin/rubymine, ELF; the
#     legacy bin/rubymine.sh wrapper ships alongside it in the same tree).
install -d %{buildroot}%{_bindir}
ln -s /opt/%{name}/bin/%{name} %{buildroot}%{_bindir}/%{name}

# --- desktop entry (Source1, packager-authored)
install -D -m 0644 %{SOURCE1} \
    %{buildroot}%{_datadir}/applications/%{name}.desktop

# --- icons: vector from the payload at scalable/; raster at the hicolor
#     slot matching its true IHDR dimensions (PNG bytes 16..23 hold the
#     big-endian width/height — read here rather than assumed, because
#     upstream does not document the raster size and hicolor requires
#     the size-exact directory).
install -D -m 0644 "$PAYLOAD"/bin/%{name}.svg \
    "%{buildroot}%{_datadir}/icons/hicolor/scalable/apps/%{name}.svg"
set -- $(od -An -tu1 -j16 -N8 "$PAYLOAD"/bin/%{name}.png)
PNGW=$(( ($1 << 24) + ($2 << 16) + ($3 << 8) + $4 ))
PNGH=$(( ($5 << 24) + ($6 << 16) + ($7 << 8) + $8 ))
if [ "$PNGW" -ne "$PNGH" ]; then
    echo "bin/%{name}.png is ${PNGW}x${PNGH}: not square" >&2
    exit 1
fi
case " 16 22 24 32 36 40 48 64 72 96 128 192 256 512 " in
    *" $PNGW "*)
        ;;
    *)
        echo "bin/%{name}.png is ${PNGW}x${PNGH}: not a standard hicolor size" >&2
        exit 1
        ;;
esac
install -D -m 0644 "$PAYLOAD"/bin/%{name}.png \
    "%{buildroot}%{_datadir}/icons/hicolor/${PNGW}x${PNGH}/apps/%{name}.png"

%check
# Static validations only — no GUI is launched inside mock.
desktop-file-validate %{buildroot}%{_datadir}/applications/%{name}.desktop
# The $PATH entry must point at the bundled launcher, which must exist and
# be executable, with its .sh wrapper alongside it.
test "$(readlink %{buildroot}%{_bindir}/%{name})" = /opt/%{name}/bin/%{name}
test -x "%{buildroot}/opt/%{name}/bin/%{name}"
test -f "%{buildroot}/opt/%{name}/bin/%{name}.sh"
# The bundled JBR 25 runtime must be present (this is why no system
# 'java' dependency exists).
test -d "%{buildroot}/opt/%{name}/jbr"
# Privileged-helper assertion (see header): no setuid/setgid payload files.
if test -n "$(find %{buildroot}/opt/%{name} -type f -perm /6000 -print -quit)"; then
    find %{buildroot}/opt/%{name} -type f -perm /6000 -print
    echo 'setuid/setgid file found in the RubyMine payload' >&2
    exit 1
fi

%files
# %license copies of the third-party inventory (from the payload tree in
# the build dir); the complete 310-entry per-component license tree also
# ships in place under /opt/rubymine/license/ via the recursive entry
# below.
%license license/third-party-libraries.html
%license license/third-party-libraries.json
%{_bindir}/%{name}
%{_datadir}/applications/%{name}.desktop
%{_datadir}/icons/hicolor/*/apps/%{name}.png
%{_datadir}/icons/hicolor/scalable/apps/%{name}.svg
# Intentional file-in-opt for a prebuilt third-party bundle (COPR-hosted
# package; Fedora proper discourages /opt). The recursive entry owns
# /opt/rubymine and every directory below it; /opt itself is owned by the
# filesystem package, %{_datadir}/applications and the hicolor size
# directories by their respective owner packages, so no other directory
# ownership is asserted here (no orphan dirs, no double-owned dirs).
/opt/%{name}

%changelog
* Wed Nov 04 2026 b08x <b08x@b08x.local> - 2026.2.4-1
- Initial packaging of the prebuilt JetBrains bundle: RubyMine 2026.2.4
  (build RM-262.11879.97)
- Installs the upstream archive verbatim under /opt/rubymine (x86_64
  only); /usr/bin/rubymine symlinks to the bundled ELF launcher
- Packager-authored desktop entry (Source1) with
  StartupWMClass=jetbrains-rubymine per upstream product-info.json
- Icons: payload SVG at hicolor/scalable plus the payload raster PNG at
  its IHDR-matched hicolor slot; icon-cache and desktop-database
  refreshes handled by the transfiletriggerin triggers in
  hicolor-icon-theme / desktop-file-utils (no scriptlets)
- Requires set is the Phase 2 verified dependency map: libglvnd-glx (not
  mesa-libGL) serves the sole system GL soname; zlib-ng-compat (not plain
  zlib) provides libz.so.1 on all three target distros; JBR 25 and JCEF
  internals are deliberately bundled under /opt/rubymine
