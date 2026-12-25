#!/bin/bash
# sudo bash uninstall-yunshu.sh          # 保留用户配置
# sudo bash uninstall-yunshu.sh --purge  # 另删普通用户的 ~/.config/YunshuCross

set -euo pipefail

if (( EUID != 0 )); then
  echo "请用 sudo 运行：sudo bash $0 [--purge]" >&2
  exit 1
fi
if (( $# > 1 )) || { (( $# == 1 )) && [[ $1 != --purge ]]; }; then
  echo "用法：sudo bash $0 [--purge]" >&2
  exit 2
fi

# 查询整个本地清单，以免把数据库错误误判为「未安装」而继续删除用户数据。
packages=$(pacman -Qq)
if grep -Fxq yunshu <<< "$packages"; then
  pacman -Rns --noconfirm yunshu
else
  echo '云枢未安装，跳过包卸载。'
fi

if [[ ${1:-} == --purge ]]; then
  getent passwd | awk -F: '$3>=1000 && $3<65534 {print $3":"$4":"$6}' | while IFS=: read -r uid gid home; do
    case "$home" in /?*) ;; *) continue ;; esac
    dir="$home/.config/YunshuCross"
    if [[ $(realpath -m "$dir") != "$dir" ]]; then
      printf '跳过非标准路径或符号链接：%s\n' "$dir" >&2
      continue
    fi
    setpriv --reuid="$uid" --regid="$gid" --clear-groups rm -rf --one-file-system -- "$dir"
  done
else
  echo '已保留用户配置。如需清除普通用户的 Cookies 与登录态，请使用 --purge。'
fi
