#!/bin/bash
# Run as root from a trusted copy, never from a live build.
set -euo pipefail
cd "$(dirname "$0")"
root=/opt/iplusplus-releases
test -s /opt/iplusplus-club/data/club.sqlite
grep -qx 'DATABASE_PATH=/opt/iplusplus-club/data/club.sqlite' /etc/iplusplus-club.env
id ippbuild >/dev/null 2>&1 || useradd --system --user-group --home-dir /var/cache/ipp-build --shell /usr/sbin/nologin ippbuild
install -d -m 0755 "$root" /etc/systemd/system/iplusplus-club.service.d
if [[ ! -L $root/current ]]; then ln -s /opt/iplusplus-club "$root/current"; fi
install -m 0755 release.py /usr/local/sbin/iplusplus-deploy
install -m 0644 iplusplus-deploy.{service,timer} /etc/systemd/system/
install -m 0644 release.conf /etc/systemd/system/iplusplus-club.service.d/
systemctl daemon-reload
systemd-analyze verify iplusplus-deploy.service iplusplus-deploy.timer iplusplus-club.service
