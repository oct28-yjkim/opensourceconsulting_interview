#!/usr/bin/env bash
# Linux Vagrant 설치. WSL에서는 이미 설치한 Windows Vagrant와 버전을 맞춘다.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"
version="$(python3 -c 'import json;print(json.load(open("versions.json"))["vagrant"])')"
if grep -qi microsoft /proc/sys/kernel/osrelease; then
  windows_vagrant='/mnt/c/Program Files/Vagrant/bin/vagrant.exe'
  [[ "$("$windows_vagrant" --version | tr -d '\r')" == "Vagrant $version" ]] || {
    echo "Install matching Windows Vagrant $version first." >&2; exit 1;
  }
fi
if command -v vagrant >/dev/null && [[ "$(vagrant --version)" == "Vagrant $version" ]]; then exit 0; fi
arch="$(dpkg --print-architecture)"
mkdir -p .cache/downloads
package="vagrant_${version}-1_${arch}.deb"
curl -fsSL "https://releases.hashicorp.com/vagrant/$version/$package" -o ".cache/downloads/$package"
curl -fsSL "https://releases.hashicorp.com/vagrant/$version/vagrant_${version}_SHA256SUMS" -o .cache/downloads/vagrant.sha256
(cd .cache/downloads; grep "  $package$" vagrant.sha256 | sha256sum --check)
sudo dpkg -i ".cache/downloads/$package"
vagrant --version
