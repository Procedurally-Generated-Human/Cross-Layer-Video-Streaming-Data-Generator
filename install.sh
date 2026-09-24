#!/usr/bin/env bash
#
# Installer for the Seeing Through the Stack testbed, Ubuntu 22.04 / 24.04 (amd64).
#
#   ./install.sh            install everything needed for TCP experiments
#   ./install.sh proxygen   build the proxygen HTTP/3 server (needed for
#                           --tm quic --server WSGI; takes 1h+ and ~10 GB)
#   ./install.sh content    download the DASH content the testbed serves (~16 GB)
#   ./install.sh p1203      install the ITU-T P.1203 QoE model (optional)
#
# Everything is installed either system-wide via apt / /usr/local, or inside
# this folder. Re-running a step is safe; finished parts are skipped.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
GO_VERSION=1.23.12          # host toolchain; the Makefile pins go1.17.8 for the build itself
CONSUL_VERSION=1.11.4
AIOQUIC_VERSION=1.2.0
VCPKG_COMMIT=b1e15efef6     # vcpkg baseline that ships proxygen 2025.05.19.00
WEB_ROOT=/var/www/html
CONTENT_BASE=https://cs1dev.ucc.ie/misl/4K_non_copyright_dataset

say()  { printf '\n### %s\n' "$*"; }
die()  { printf 'error: %s\n' "$*" >&2; exit 1; }

[ "$(uname -s)" = Linux ] || die "this installer only supports Linux"
[ "$(uname -m)" = x86_64 ] || die "this installer only supports amd64 (x86_64)"
command -v apt-get >/dev/null || die "this installer expects a Debian/Ubuntu system with apt"

# ---------------------------------------------------------------- core --
install_core() {
    say "Installing system packages"
    sudo apt-get update
    sudo apt-get install -y \
        build-essential git curl wget unzip net-tools iproute2 libcap2-bin \
        python3 python3-venv python3-pip python3-pandas \
        mininet openvswitch-switch openvswitch-testcontroller \
        caddy

    # mininet's Controller class wants a binary called `controller`; Ubuntu ships
    # it as ovs-testcontroller. The matching service must not hold the port.
    if [ ! -e /usr/local/bin/controller ]; then
        sudo ln -s /usr/bin/ovs-testcontroller /usr/local/bin/controller
    fi
    sudo systemctl disable --now openvswitch-testcontroller 2>/dev/null || true

    say "Go toolchain"
    if command -v go >/dev/null && [ "$(go version | sed -E 's/.*go1\.([0-9]+).*/\1/')" -ge 21 ]; then
        echo "found $(go version), keeping it"
    else
        echo "installing Go ${GO_VERSION} to /usr/local/go"
        curl -fsSL -o /tmp/go.tgz "https://go.dev/dl/go${GO_VERSION}.linux-amd64.tar.gz"
        sudo rm -rf /usr/local/go
        sudo tar -C /usr/local -xzf /tmp/go.tgz
        rm -f /tmp/go.tgz
        echo 'export PATH=$PATH:/usr/local/go/bin' | sudo tee /etc/profile.d/godash-go.sh >/dev/null
        export PATH=$PATH:/usr/local/go/bin
    fi

    say "consul ${CONSUL_VERSION} (only used by the collaborative mode)"
    if command -v consul >/dev/null; then
        echo "found $(consul version | head -1), keeping it"
    else
        curl -fsSL -o /tmp/consul.zip "https://releases.hashicorp.com/consul/${CONSUL_VERSION}/consul_${CONSUL_VERSION}_linux_amd64.zip"
        unzip -o -q /tmp/consul.zip -d /tmp/consul_bin
        sudo install -m 755 /tmp/consul_bin/consul /usr/local/bin/consul
        rm -rf /tmp/consul.zip /tmp/consul_bin
    fi

    say "D-ITG (VoIP traffic generator)"
    if command -v ITGSend >/dev/null; then
        echo "found ITGSend, keeping it"
    else
        make -C "${ROOT}/D-ITG-2.8.1-r1023/src"
        sudo make -C "${ROOT}/D-ITG-2.8.1-r1023/src" install
    fi

    say "aioquic ${AIOQUIC_VERSION} (bulk-transfer HTTP/3 client and server)"
    if [ ! -x "${ROOT}/aioquic/env/bin/python3" ]; then
        python3 -m venv "${ROOT}/aioquic/env"
        "${ROOT}/aioquic/env/bin/pip" install --quiet "aioquic==${AIOQUIC_VERSION}" starlette jinja2 wsproto
    fi
    if [ ! -f "${ROOT}/aioquic/examples/htdocs/bulk_file.bin" ]; then
        echo "creating 100 MiB bulk transfer file"
        head -c 104857600 /dev/urandom > "${ROOT}/aioquic/examples/htdocs/bulk_file.bin"
    fi

    say "Testbed host names in /etc/hosts"
    grep -q "www.godashbed.org"  /etc/hosts || echo "10.0.0.1 www.godashbed.org" | sudo tee -a /etc/hosts >/dev/null
    grep -q "www.godashbed2.org" /etc/hosts || echo "10.0.2.0 godashbed2.org www.godashbed2.org" | sudo tee -a /etc/hosts >/dev/null

    say "Web root ${WEB_ROOT}"
    sudo mkdir -p "${WEB_ROOT}"
    sudo chown "$USER" "${WEB_ROOT}"

    say "Building the goDASH players"
    make -C "${ROOT}"

    cat <<MSG

Core install finished.

Next steps:
  ./install.sh content     download the DASH content (needed for any experiment)
  ./install.sh proxygen    only if you want QUIC experiments (--tm quic)
  cd testbed && sudo python3 ./testbed.py --help

If Go was installed just now, open a new shell (or run: export PATH=\$PATH:/usr/local/go/bin).
MSG
}

# ------------------------------------------------------------ proxygen --
install_proxygen() {
    say "proxygen HTTP/3 server via vcpkg (long build: 1h+, ~10 GB disk)"
    sudo apt-get install -y cmake ninja-build pkg-config zip tar git curl build-essential
    if [ ! -d "${ROOT}/vcpkg" ]; then
        git clone https://github.com/microsoft/vcpkg.git "${ROOT}/vcpkg"
    fi
    git -C "${ROOT}/vcpkg" checkout -q "${VCPKG_COMMIT}"
    [ -x "${ROOT}/vcpkg/vcpkg" ] || "${ROOT}/vcpkg/bootstrap-vcpkg.sh" -disableMetrics
    "${ROOT}/vcpkg/vcpkg" install proxygen
    HQ="${ROOT}/vcpkg/installed/x64-linux/tools/proxygen/hq"
    [ -x "$HQ" ] || die "build finished but $HQ is missing"
    echo "hq server ready: $HQ"
}

# ------------------------------------------------------------- content --
install_content() {
    say "Downloading DASH content into ${WEB_ROOT} (about 16 GB, from cs1dev.ucc.ie)"
    sudo mkdir -p "${WEB_ROOT}"
    sudo chown "$USER" "${WEB_ROOT}"
    fetch() {   # fetch <folder name> <url path under CONTENT_BASE>
        local folder="$1" url="${CONTENT_BASE}/$2/"
        mkdir -p "${WEB_ROOT}/${folder}"
        ( cd "${WEB_ROOT}/${folder}" && wget -c -r -np -nH --cut-dirs=3 -R "index.html*" "${url}" )
    }
    fetch tos_4sec_main  4_sec/x264/tearsofsteel/DASH_Files/main     # VoD client (godash-vod)
    fetch bbb_2sec_main  2_sec/x264/bbb/DASH_Files/main              # live client (godash-lll)
    echo "content ready under ${WEB_ROOT}"
}

# --------------------------------------------------------------- p1203 --
install_p1203() {
    say "ITU-T P.1203 QoE model (optional, used when QoE is 'on' in the player config)"
    if [ ! -d "${ROOT}/itu-p1203" ]; then
        git clone https://github.com/itu-p1203/itu-p1203.git "${ROOT}/itu-p1203"
    fi
    # the players run as root inside mininet, so this goes into the system python
    sudo python3 -m pip install --break-system-packages "${ROOT}/itu-p1203"
    echo "P.1203 asks you to accept its licence on first use; run once:"
    echo "  cd ${ROOT}/itu-p1203 && sudo python3 -m itu_p1203 examples/mode0.json"
}

case "${1:-core}" in
    core)      install_core ;;
    proxygen)  install_proxygen ;;
    content)   install_content ;;
    p1203)     install_p1203 ;;
    -h|--help|help) sed -n '2,14p' "$0" ;;
    *) die "unknown step '$1' (use: core | proxygen | content | p1203)" ;;
esac
