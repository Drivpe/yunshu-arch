#!/usr/bin/env bash
set -euo pipefail

version=$(sed -n 's/^pkgver=//p' out/PKGBUILD)
rel=$(sed -n 's/^pkgrel=//p' out/PKGBUILD)
[[ $version =~ ^[0-9]+(\.[0-9]+){3}$ && $rel =~ ^[1-9][0-9]*$ ]]
tag="v$version-$rel"
api='repos/{owner}/{repo}/releases'
db=(out/yunshu.{db,files}{,.tar.gz})

check_base() {
    [[ $(gh api "$api/latest" --jq .id) == "$BASE_RELEASE" ]] || {
        echo 'Release 已改变，请重新运行' >&2
        exit 1
    }
    [[ $(git ls-remote --exit-code origin refs/heads/main | cut -f1) == "$(git rev-parse HEAD)" ]] || {
        echo 'main 已改变，请重新运行' >&2
        exit 1
    }
}

latest=$(gh api "$api/latest")
if [[ $(jq -r .tag_name <<< "$latest") == "$tag" ]]; then
    verified=$(python3 ci/release.py verify <<< "$latest")
    [[ $verified == "$version-$rel" ]]
elif [[ $ACTION == build ]]; then
    check_base
    pkg="out/yunshu-$version-$rel-x86_64.pkg.tar.zst"
    id=$(gh api --paginate "$api?per_page=100" --jq ".[] | select(.draft and .tag_name == \"$tag\") | .id")
    if [[ -z $id ]]; then
        gh release create "$tag" --draft --target "$GITHUB_SHA" --title "yunshu $version-$rel" \
            --notes-file out/notes
        id=$(gh release view "$tag" --json databaseId --jq .databaseId)
    fi
    [[ $id =~ ^[0-9]+$ ]]
    draft=$(gh api "$api/$id")
    [[ $(jq -r .body <<< "$draft") == "$(<out/notes)" && $(jq -r .draft <<< "$draft") == true ]]
    for file in "$pkg" "${db[@]}"; do
        existing=$(jq -r --arg n "${file##*/}" '.assets[] | select(.name == $n) | .digest' <<< "$draft")
        if [[ -z $existing ]]; then
            gh release upload "$tag" "$file"
        elif [[ $existing != "sha256:$(sha256sum "$file" | cut -d' ' -f1)" ]]; then
            echo "草稿附件冲突，拒绝覆盖：$file" >&2
            exit 1
        fi
    done
    verified=$(gh api "$api/$id" | python3 ci/release.py verify)
    [[ $verified == "$version-$rel" ]]
    check_base
    gh release edit "$tag" --draft=false --latest
    [[ $(gh api "$api/latest" --jq .id) == "$id" ]]
else
    echo 'Release 与待同步的索引不匹配，请重新运行完整工作流' >&2
    exit 1
fi

cp out/PKGBUILD PKGBUILD
cp "${db[@]}" docs/x86_64/
git add PKGBUILD docs/x86_64/yunshu.{db,files}{,.tar.gz}
if ! git diff --cached --quiet; then
    git -c user.name='github-actions[bot]' \
        -c user.email='41898282+github-actions[bot]@users.noreply.github.com' \
        commit -m "upgpkg: yunshu $version-$rel (auto)"
    git push origin HEAD:main
fi
