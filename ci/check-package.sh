#!/usr/bin/env bash
set -euo pipefail

export LC_ALL=C
bsdtar -tvf "$1" | awk '
function reject(reason) { print reason > "/dev/stderr"; failed = 1 }
function expect(path, mode) {
    if (!(path in entries) || entries[path] !~ mode) reject("Invalid or missing: " path)
}
BEGIN { root = "opt/apps/yunshu/files/" }
{
    path = $NF
    if ($1 ~ /^l/) path = $(NF-2)
    if (path in entries) reject("Duplicate: " path)
    entries[path] = $1
    if ($0 ~ /files\/plugin(\/|$)|config\.db|files\/(socket|tmp|logs)\/.+|files\/config\/[0-9a-f]{32}\//)
        reject("Unexpected content: " path)
    if ($1 ~ /[sS]/) reject("Unexpected privileged mode: " path)
}
END {
    expect(".INSTALL", "^-")
    expect("usr/bin/yunshu", "^l")
    split("bin/yunshu bin/yunshu-daemon bin/yunshu-updater yunshu-cross chrome-sandbox", bins)
    for (i in bins) expect(root bins[i], "^-rwx")
    split("socket tmp logs", dirs)
    for (i in dirs) expect(root dirs[i] "/", "^d")
    split("package.json index.js libsdk.so ysapi_node.linux-x64-gnu.node", sdk)
    for (i in sdk) expect(root "resources/app.asar.unpacked/node_modules/sdk/" sdk[i], "^-")
    expect(root "bin/libtunnel.so", "^-")
    expect("usr/lib/systemd/system/yunshu-daemon.service", "^-")
    expect("usr/lib/systemd/system/yunshu-updater.service", "^-")
    exit failed
}'
