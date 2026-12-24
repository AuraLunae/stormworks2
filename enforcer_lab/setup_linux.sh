#!/usr/bin/env bash
# Ubuntu / Debian (64-bit, WSL2 included): installs what the trials need. Wine is fetched from the system's own packages, it is not in this kit.
set -euo pipefail
cd "$(dirname "$0")"
missing=()
{ [ -x /usr/lib/wine/wine64 ] || command -v wine64 >/dev/null || command -v wine >/dev/null; } && command -v wineboot >/dev/null || missing+=(wine64 wine)
command -v xvfb-run >/dev/null || missing+=(xvfb xauth)
command -v ip >/dev/null || missing+=(iproute2)
command -v unshare >/dev/null || missing+=(util-linux)
command -v pkill >/dev/null || missing+=(procps)
command -v python3 >/dev/null || missing+=(python3)
python3 -c 'import numpy' 2>/dev/null || missing+=(python3-numpy)
if [ ${#missing[@]} -gt 0 ]; then
  echo "Installing: ${missing[*]}"; sudo=""; [ "$(id -u)" = 0 ] || sudo=sudo
  $sudo apt-get update -qq; $sudo env DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends "${missing[@]}" >/dev/null
fi
python3 -c 'import numpy' 2>/dev/null || python3 -m pip install -q numpy
python3 -c 'import lupa.lua53' 2>/dev/null || python3 -m pip install -q lupa 2>/dev/null || python3 -m pip install -q --break-system-packages lupa || echo "lupa could not be installed: slips in Lua will not be found before a trial"
[ -f game/server64.exe ] && [ -d game/rom/data/definitions ] || { echo "game/ is not complete: unpack all the zip files into the same place"; exit 1; }
echo "Ready. Next: python3 lab.py fire still_1000"
