#!/usr/bin/env bash
set -euo pipefail

pacman -Syu --noconfirm --needed base-devel libarchive
useradd -m -u "$(stat -c %u /work)" builder
runuser -u builder -- makepkg --nodeps --noconfirm
pkg=(yunshu-*.pkg.tar.zst)
[[ ${#pkg[@]} == 1 ]]
bash check-package.sh "${pkg[0]}"
runuser -u builder -- mkdir repo
runuser -u builder -- repo-add repo/yunshu.db.tar.gz "${pkg[0]}"
cp --remove-destination repo/yunshu.db.tar.gz repo/yunshu.db
cp --remove-destination repo/yunshu.files.tar.gz repo/yunshu.files
mv "${pkg[0]}" repo/
