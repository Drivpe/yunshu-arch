# yunshu-arch

为 Arch Linux 及其衍生发行版打包[云枢（YunShu）](https://www.eaglecloud.com)零信任客户端。仅支持 `x86_64`。

**这是社区包，不是厂商发行版。** 保留 VPN 隧道、认证界面、桌面集成、`yunshu-updater` 及其 systemd 单元。安装脚本不会主动启用 updater，但它仍可能运行。不能假设只有 pacman 会更新程序文件。

本包不执行厂商安装脚本，不提供 DLP 插件、截图审计或 setuid 注入。若组织要求这些合规能力，请使用厂商官方安装包。使用前请确认组织允许使用本包。

## 从 pacman 仓库安装

将以下内容加入 `/etc/pacman.conf`，不要重复添加 `[yunshu]` 段：

```ini
[yunshu]
Server = https://github.com/Drivpe/yunshu-arch/releases/latest/download
SigLevel = Optional
```

仓库未签名。`Optional` 仅在本仓库允许缺少签名。数据库里的 SHA-256 能校验下载内容是否一致，不能证明发布者身份。若不接受此信任方式，请先审查配方再自行构建。

下列命令会同时升级系统。请先查看发行版的升级通知：

```bash
sudo pacman -Syu yunshu
```

如果旧配置使用 `cdn.jsdelivr.net/.../docs/x86_64`，请改用上面的 Release 地址。Git 中只有索引，没有软件包。混用缓存索引和最新附件可能导致 404 或校验失败。若恰逢切换版本，重新同步并完整升级，不要跳过校验。

## 自行构建

需要 `git` 和 `base-devel`。使用普通用户执行：

```bash
git clone https://github.com/Drivpe/yunshu-arch.git
cd yunshu-arch
# 先审查 PKGBUILD、yunshu.install 和来源，再执行：
makepkg -si
```

`makepkg` 直接从厂商 CDN 获取 deb 并核对配方中的 SHA-256。若厂商删除了旧版本，构建会失败。请核实新版来源，不要关闭校验。

## 启动与升级

有控制终端时，首次安装会询问是否启用后台服务，按回车表示同意。若跳过，可手动执行：

```bash
sudo systemctl enable --now yunshu-daemon
```

运行 `yunshu` 或在应用菜单选择「云枢」。首次登录的企业标识请向企业 IT 索取。

从 `2.3.10.30-3` 起，pacman 将 `app_config.json` 和 `private_ctl.conf` 作为配置文件管理。升级后如有 `.pacnew`，请核对后合并。需要重启后台时，先确认可以中断 VPN，再执行 `sudo systemctl try-restart yunshu-daemon`。

## 卸载

先退出界面并确认可以断开连接，然后执行：

```bash
sudo pacman -Rns yunshu
```

卸载钩子会尝试停止服务、移除自启动项、清理运行时凭证和策略缓存。若 `/etc/pacman.conf` 直接包含 `[yunshu]`，它会备份原文件，校验新配置后替换。若配置由 `Include`、符号链接或其他工具管理，请手动检查。`-n` 不会新建 `.pacsave`，已有 `.pacsave` 和 `.pacnew` 仍需自行检查。

默认保留用户目录 `~/.config/YunshuCross/`，其中可能有 Cookies 和登录态。确认不再需要后，可用对应用户身份删除。辅助脚本 `uninstall-yunshu.sh --purge` 会尝试清除**所有普通用户**的该目录，不适用于只清理当前用户。实际卸载逻辑取决于已安装版本自带的钩子。

## 维护与故障恢复

- 每日检查厂商 Linux、Ubuntu、x86_64 渠道。渠道可能晚于企业内部版本。手动运行工作流可指定四段数字版本，不能降级。
- 只要改动 `PKGBUILD` 或 `yunshu.install`，就要提升 `pkgrel`。上游版本自动升级时重置为 `1`。工作流拒绝覆盖同版本包。
- 定时任务仅在已发布记录与数据库、附件一致时使用强 ETag 条件请求。ETag 是缓存验证器，不是签名。手动运行会重新下载并核验源包。同版本摘要异常时须先调查，不能只改校验值。
- 新上游版本的初始摘要来自厂商 HTTPS 下载，不是独立签名。PR 只能检查和构建。主分支才可把通过校验的草稿设为 Latest，随后同步 Git 中的配方和索引。历史附件仍在对应 Release 中。
- 草稿上传中断时，优先重跑失败的发布任务。它会核对草稿和原构建产物，只上传缺少的附件。重新打包可能改变摘要，若内容冲突请人工核查草稿，不要覆盖旧包。保留 Release 说明中的机器记录。
- 若发布成功而 Git 推送中断，重新运行完整工作流即可校验并同步索引。`latest/download` 只提供当前版本。旧索引指向的包仍可在历史 Release 中找到，但使用旧索引访问 Latest 可能返回 404。

本地回归使用 Python 3.11 及以上版本的标准库。构建出的包可用 Arch 自带工具检查：

```bash
python3 -B -m unittest discover -s ci
bash ci/check-package.sh "$(makepkg --packagelist)"
```

## 许可

云枢为杭州亿格云科技（EagleCloud）所有的闭源商业软件。GitHub Releases 分发社区重打包的二进制文件，本项目不主张对厂商软件的任何权利。
