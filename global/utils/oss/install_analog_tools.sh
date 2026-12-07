#!/usr/bin/env bash
# =============================================================================
# install_analog_tools.sh — open-source analog design / layout tools the tool
# image does not ship, built / installed for the image (same OS / arch / libc /
# python3) into a host directory cbflow-oss mounts (lsf(oss,tools_dir) →
# CBFLOW_OSS_TOOLS):
#
#   install_analog_tools.sh [<tools_dir>]        default: $HOME/eda/tools/oss
#   ANALOG_TOOLS="glayout qucsator align"        subset to install (default all)
#
#   glayout     OpenFASOC's gdsfactory-based analog layout generator (sky130 /
#               gf180 PCells: nmos / pmos / via_stack / diff pair / current
#               mirror …) → <tools_dir>/python_analog. cbflow-oss exports
#               CBFLOW_OSS_PYTHON_ANALOG=<tools_dir>/python_analog; callers put
#               it first on their own sys.path. Not on PYTHONPATH: it pins
#               gdsfactory 7.7 / numpy 1.26, the image ships gdsfactory 9 /
#               numpy 2 (and python/ holds antlr4 4.13 — see install_pytools.sh).
#               glayout 0.2.0 declares numpy<=1.24 / klayout<=0.29, which have
#               no python 3.12 aarch64 wheels: it is installed --no-deps with
#               numpy 1.26.4 and the image's KLayout 0.30. gdstk 0.9.60 has no
#               aarch64 wheel: built from source against a static qhull 2020.2.
#   qucsator_rf the qucs-s RF / S-parameter simulator backend (GPL-2.0 tool;
#               qucs-s is in the image, its simulator is not)
#               → <tools_dir>/qucsator_rf/<ver>/, bin/qucsator_rf, bin/qucsconv_rf
#   align       ALIGN analog layout automation (BSD-3-Clause; C++ PnR + python),
#               built as a wheel (CMake fetches boost headers, lpsolve, CBC,
#               spdlog, json, superlu) → <tools_dir>/align/python (own target:
#               it needs pydantic<2, glayout needs pydantic 2),
#               bin/schematic2layout (wrapper: schematic2layout <dir> -p <pdk>)
#
# The image has no python3-dev: the C-extension builds (gdstk, ALIGN's PnR
# module) use the headers of the image's exact libpython3.X-dev package,
# unpacked (no root) into <tools_dir>/deps/pydev. Build-only deps live in
# <tools_dir>/deps, wheels in <tools_dir>/wheels, sources in <tools_dir>/src.
# Versions are pinned; each component is skipped when its stamp matches.
# =============================================================================
set -euo pipefail

GLAYOUT_PKGS=(
    "glayout==0.2.0"
)
GLAYOUT_DEPS=(
    "gdsfactory==7.7.0"
    "gdstk==0.9.60"
    "numpy==1.26.4"
    "pandas==2.2.3"
    "matplotlib==3.9.4"
    "prettyprint==0.1.5"
    "prettyprinttree==2.0.1"
    "docopt==0.6.2"
    "svgutils==0.3.4"
    "nltk==3.9.1"
)
QHULL_TAG="2020.2"
QUCSATOR_REPO="https://github.com/ra3xdh/qucsator_rf"
QUCSATOR_TAG="1.0.8"
ALIGN_REPO="https://github.com/ALIGN-analoglayout/ALIGN-public"
ALIGN_COMMIT="8d3cc2e9aa5511315203eb5cbfd00d2c88fdbd18"   # master 2026-09-15 (last tag v1.0 is 2020)

TOOLS_DIR="${1:-${CBFLOW_OSS_TOOLS:-$HOME/eda/tools/oss}}"
ANALOG_TOOLS="${ANALOG_TOOLS:-glayout qucsator align}"

# ── host side: re-run this script inside the tool image ──────────────────────
if [ -z "${CBFLOW_OSS_ANALOG_IN_IMAGE:-}" ]; then
    mkdir -p "$TOOLS_DIR/bin"
    TOOLS_DIR="$(cd "$TOOLS_DIR" && pwd -P)"
    HERE="$(cd "$(dirname "$0")" && pwd -P)"
    CBFLOW_OSS_TOOLS="$TOOLS_DIR" \
        "$HERE/../../bin/cbflow-oss" exec -- env CBFLOW_OSS_ANALOG_IN_IMAGE=1 \
        ANALOG_TOOLS="$ANALOG_TOOLS" bash "$HERE/$(basename "$0")" "$TOOLS_DIR"
    exit $?
fi

# ── inside the image ─────────────────────────────────────────────────────────
DEPS="$TOOLS_DIR/deps"; WHEELS="$TOOLS_DIR/wheels"; SRC="$TOOLS_DIR/src"
mkdir -p "$DEPS" "$WHEELS" "$SRC" "$TOOLS_DIR/bin"
JOBS="$(nproc 2>/dev/null || echo 4)"
PIP=(pip3 install --quiet --no-warn-script-location --disable-pip-version-check)
log() { echo "[install_analog_tools] $*"; }
quiet() { local l="$1"; shift; "$@" >"$l" 2>&1 || { tail -40 "$l" >&2; echo "FAILED: $* (log $l)" >&2; exit 1; }; }
stamp_ok() { [ -f "$1" ] && [ "$(cat "$1")" = "$2" ]; }

# python headers of the image's own libpython (no python3-dev in the image)
pydev() {
    local pyv arch ver deb url base
    pyv="$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
    PYINC="$DEPS/pydev/usr/include/python$pyv"
    [ -f "$PYINC/Python.h" ] && return 0
    arch="$(dpkg --print-architecture)"
    ver="$(dpkg-query -W -f='${Version}' "libpython$pyv-stdlib")"
    case "$arch" in
        amd64|i386) base="http://archive.ubuntu.com/ubuntu/pool/main/p/python$pyv" ;;
        *)          base="http://ports.ubuntu.com/ubuntu-ports/pool/main/p/python$pyv" ;;
    esac
    deb="$DEPS/libpython$pyv-dev.deb"
    url="$base/libpython$pyv-dev_${ver}_$arch.deb"
    log "python $pyv headers: $url"
    if ! curl -sfL -o "$deb" "$url"; then
        # superseded in the pool: the release build (same ABI)
        url="$base/libpython$pyv-dev_${ver%%ubuntu*}_$arch.deb"
        log "  not in the pool — $url"
        curl -sfL -o "$deb" "$url"
    fi
    rm -rf "$DEPS/pydev"; dpkg-deb -x "$deb" "$DEPS/pydev"; rm -f "$deb"
    [ -f "$PYINC/Python.h" ] || { echo "no Python.h in $url" >&2; exit 1; }
}
pybuild_env() {   # compiler / CMake see the unpacked headers
    pydev
    export CPATH="$PYINC:$DEPS/pydev/usr/include${CPATH:+:$CPATH}"
    export CMAKE_ARGS="-DPython_INCLUDE_DIR=$PYINC -DPython3_INCLUDE_DIR=$PYINC -DPYTHON_INCLUDE_DIR=$PYINC"
    export SKBUILD_CONFIGURE_OPTIONS="$CMAKE_ARGS"   # scikit-build (classic: ALIGN)
}

# ── glayout ──────────────────────────────────────────────────────────────────
install_glayout() {
    local target="$TOOLS_DIR/python_analog" want
    want="${GLAYOUT_PKGS[*]} ${GLAYOUT_DEPS[*]}"
    if stamp_ok "$target/.cbflow_stamp" "$want"; then log "glayout: up to date"; return 0; fi
    pybuild_env
    # qhull (static, build-only) for gdstk
    if [ ! -f "$DEPS/qhull/lib/libqhullstatic_r.a" ]; then
        log "qhull $QHULL_TAG"
        rm -rf "$SRC/qhull"
        git clone --quiet --depth 1 -b "$QHULL_TAG" https://github.com/qhull/qhull "$SRC/qhull" 2>/dev/null
        cmake -S "$SRC/qhull" -B "$SRC/qhull/build" -DCMAKE_BUILD_TYPE=Release -Wno-dev \
              -DCMAKE_POSITION_INDEPENDENT_CODE=ON -DBUILD_SHARED_LIBS=OFF \
              -DCMAKE_INSTALL_PREFIX="$DEPS/qhull" >/dev/null
        quiet "$SRC/qhull/build.log" cmake --build "$SRC/qhull/build" -j"$JOBS"
        cmake --install "$SRC/qhull/build" >/dev/null
    fi
    if ! ls "$WHEELS"/gdstk-0.9.60-*.whl >/dev/null 2>&1; then
        log "gdstk 0.9.60 (wheel from source)"
        CMAKE_PREFIX_PATH="$DEPS/qhull" pip3 wheel --quiet --no-deps --disable-pip-version-check \
            -w "$WHEELS" "gdstk==0.9.60"
    fi
    log "glayout → $target"
    rm -rf "$target"; mkdir -p "$target"
    "${PIP[@]}" --target "$target" --no-deps "${GLAYOUT_PKGS[@]}"
    "${PIP[@]}" --target "$target" --find-links "$WHEELS" "${GLAYOUT_DEPS[@]}" 2>&1 \
        | grep -v -e "^ERROR: pip's dependency resolver" -e "requires .*, but you have" || true
    (cd /tmp && PYTHONPATH="$target" python3 -c 'import glayout, gdsfactory, gdstk, numpy
from glayout import sky130, gf180, nmos, pmos, via_stack
print("glayout OK  gdsfactory", gdsfactory.__version__, " numpy", numpy.__version__, " gdstk", gdstk.__version__)')
    echo "$want" > "$target/.cbflow_stamp"
}

# ── qucsator_rf ──────────────────────────────────────────────────────────────
install_qucsator() {
    local prefix="$TOOLS_DIR/qucsator_rf/$QUCSATOR_TAG" s="$SRC/qucsator_rf"
    if [ -x "$prefix/bin/qucsator_rf" ]; then
        log "qucsator_rf $QUCSATOR_TAG: up to date"
    else
        log "qucsator_rf $QUCSATOR_TAG"
        [ -d "$s/.git" ] || git clone --quiet "$QUCSATOR_REPO" "$s"
        git -C "$s" fetch --quiet --tags origin
        git -C "$s" -c advice.detachedHead=false checkout --quiet "$QUCSATOR_TAG"
        rm -rf "$s/build"
        cmake -S "$s" -B "$s/build" -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$prefix" -Wno-dev >/dev/null
        quiet "$s/build/build.log" cmake --build "$s/build" -j"$JOBS"
        cmake --install "$s/build" >/dev/null
    fi
    ln -sfn "../qucsator_rf/$QUCSATOR_TAG/bin/qucsator_rf" "$TOOLS_DIR/bin/qucsator_rf"
    ln -sfn "../qucsator_rf/$QUCSATOR_TAG/bin/qucsconv_rf" "$TOOLS_DIR/bin/qucsconv_rf"
    # verify: a resistive divider DC operating point (V(out) = 0.5 V)
    local t; t="$(mktemp -d)"
    printf '%s\n' 'Vdc:V1 in gnd U="1 V"' 'R:R1 in out R="1 kOhm"' 'R:R2 out gnd R="1 kOhm"' \
        '.DC:DC1 Temp="26.85" reltol="0.001" abstol="1 pA" vntol="1 uV" saveOPs="no" MaxIter="150" saveAll="no" convHelper="none" Solver="CroutLU"' > "$t/div.net"
    "$TOOLS_DIR/bin/qucsator_rf" -i "$t/div.net" -o "$t/div.dat" >/dev/null
    local v; v="$(grep -A1 '<indep out.V' "$t/div.dat" | tail -1 | tr -d ' ')"
    rm -rf "$t"
    python3 -c "import sys; sys.exit(abs(float('$v') - 0.5) > 1e-9)" \
        || { echo "qucsator_rf: divider V(out) = '$v', expected 0.5" >&2; exit 1; }
    log "qucsator_rf OK  ($("$TOOLS_DIR/bin/qucsator_rf" -v | head -1); divider V(out) = $v V)"
}

# ── ALIGN ────────────────────────────────────────────────────────────────────
install_align() {
    local target="$TOOLS_DIR/align/python" s="$SRC/ALIGN-public"
    if stamp_ok "$target/.cbflow_stamp" "$ALIGN_COMMIT"; then
        log "ALIGN ${ALIGN_COMMIT:0:10}: up to date"
    else
        pybuild_env
        [ -d "$s/.git" ] || git clone --quiet "$ALIGN_REPO" "$s"
        git -C "$s" fetch --quiet origin
        git -C "$s" -c advice.detachedHead=false checkout --quiet "$ALIGN_COMMIT"
        local whl
        whl="$(ls "$WHEELS"/align_analoglayout-*.whl 2>/dev/null | head -1 || true)"
        if [ -z "$whl" ] || [ "$(cat "$WHEELS/.align_commit" 2>/dev/null)" != "$ALIGN_COMMIT" ]; then
            log "ALIGN ${ALIGN_COMMIT:0:10} (wheel: C++ PnR + CBC / lpsolve; ~15-30 min)"
            rm -rf "$s/_skbuild" "$WHEELS"/align_analoglayout-*.whl
            # CBC 2.10.5's config.guess (2007) does not know aarch64: give its
            # autoconf configures the build / host triplet via a site file
            printf 'ac_cv_build=%s-unknown-linux-gnu\nac_cv_host=%s-unknown-linux-gnu\n' \
                "$(uname -m)" "$(uname -m)" > "$DEPS/config.site"
            (cd "$s" && CONFIG_SITE="$DEPS/config.site" MAX_JOBS="$JOBS" pip3 wheel --quiet --no-deps --disable-pip-version-check -w "$WHEELS" .)
            echo "$ALIGN_COMMIT" > "$WHEELS/.align_commit"
            whl="$(ls "$WHEELS"/align_analoglayout-*.whl | head -1)"
        fi
        log "ALIGN → $target"
        rm -rf "$target"; mkdir -p "$target"
        "${PIP[@]}" --target "$target" "$whl" 2>&1 \
            | grep -v -e "^ERROR: pip's dependency resolver" -e "requires .*, but you have" || true
        echo "$ALIGN_COMMIT" > "$target/.cbflow_stamp"
    fi
    cat > "$TOOLS_DIR/bin/schematic2layout" <<'EOF'
#!/usr/bin/env bash
# ALIGN schematic2layout (install_analog_tools.sh): own python target, pydantic<2
d="$(cd "$(dirname "$0")/../align/python" && pwd -P)"
PYTHONPATH="$d" exec python3 "$d/bin/schematic2layout.py" "$@"
EOF
    chmod +x "$TOOLS_DIR/bin/schematic2layout"
    (cd /tmp && PYTHONPATH="$target" python3 -c 'import align, align.PnR; print("ALIGN OK ", align.__version__)')
}

for t in $ANALOG_TOOLS; do
    case "$t" in
        glayout)  install_glayout ;;
        qucsator) install_qucsator ;;
        align)    install_align ;;
        *) echo "unknown analog tool '$t' (glayout qucsator align)" >&2; exit 2 ;;
    esac
done
log "done → $TOOLS_DIR  ($(du -sh "$TOOLS_DIR" | cut -f1))"
