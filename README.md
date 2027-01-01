# dns-query

并发查询公共 DNS、DoH 和本机解析器，按 TCP 连接成功率、来源数、延迟中位数及波动选择 IPv4。可逐域名校验 TLS 证书或执行 HTTPS HEAD，再增量更新 hosts。内置 GitHub 预设共 34 个域名。

## 免安装启动

完整复制项目，保留 `vendor/`。首次运行会校验并解压当前平台的 CPython 3.12.16 到项目下的 `.runtime/`，直接加载内置 dnspython 2.8.0，无需系统 Python、pip、Git Bash 或联网下载。请放在可写且可信的目录，首次启动后可重复使用。DNS 查询和测速需要网络。

| 平台 | 入口 | 状态 |
| --- | --- | --- |
| Windows 11 x64 | `.\dns-query.cmd` | 已在 Windows 11 专业版验证 |
| Windows 10 x64 1803 及以上 | `.\dns-query.cmd` | 使用系统 PowerShell 和 tar.exe，待验收 |
| Ubuntu x86_64 | `sh ./dns-query` | 使用系统 sh、tar、gzip、sha256sum、grep 和 CA 证书，待验收 |

Windows PowerShell 示例

```powershell
.\dns-query.cmd --help
.\dns-query.cmd api.github.com --ipv4-only --check https --stats
.\dns-query.cmd --preset github --fastest --ipv4-only --format json -o github.json
.\dns-query.cmd preview --preset github --diff --stats
```

Ubuntu 示例

```sh
sh ./dns-query api.github.com --ipv4-only --check tls
sh ./dns-query preview --preset github --diff --progress
```

也可使用已有 Python 3.10+ 执行 `python -m src`。保留 `bash src/apply-hosts.sh` 入口。内置运行时面向 x64。依赖版本及校验值见 [vendor](vendor/README.md)。

## 查询和测速

以下示例用 `dns-query` 代指本平台入口。查询可混用位置参数、`--preset github`、`--from-file names.txt`。文件每行一个域名，跳过空行和以 # 开头的注释。输入经过 IDNA 转换、校验及去重。

```text
dns-query github.com --ipv4-only --fast
dns-query api.github.com --dns 1.1.1.1 --dns 8.8.8.8 --no-doh
dns-query --from-file presets/github.txt --format json
dns-query --preset github --fastest --format hosts -o github.hosts
dns-query cache stats
dns-query cache clear
```

| 参数 | 行为 |
| --- | --- |
| 默认 | A 和 AAAA 分别取得至少两个不同提供方的有效回答后早停，或等到任务结束。系统 DNS 和 OS 算同一来源，同一服务的 DNS 和 DoH 也只计一次 |
| `--fast` | 默认使用 AliDNS、Cloudflare 和本机回退，跳过 DoH，取首个有效回答，可能只有一种地址类型 |
| `--full` | 收集全部来源。需要全新查询时加 `--refresh` |
| `--strict` | 收集全部来源，只保留至少两方共同返回的 IP。CDN 可能因此没有候选 |
| `--dns IP`、`--no-doh` | 替换传统公共 DNS 列表、关闭 DoH。本机回退仍启用，OS 可能返回现有 hosts 记录 |
| `--workers`、`--dns-workers`、`--probe-workers` | 同时处理的域名数、全局 DNS 和测速线程上限，默认 8、32、16 |
| `--timeout`、`--probe-timeout` | 公共 DNS 请求默认 3 秒，单次探测默认 2 秒 |
| `--budget 秒` | 限制每个域名等待 DNS 结果的时间。已运行的系统解析及网络调用可能延后进程退出 |
| `--fastest`、`--check tcp` | 同批次共享每个 IPv4 的 443 端口探测数据。默认 3 次，`--probes N` 可调整 |
| `--check tls` | 按排名逐个连接 IP，以原域名发送 SNI 并校验证书，选择第一个通过的地址 |
| `--check https` | 再发送 HEAD /，仅接受 2xx 或 3xx。部分可用服务会拒绝 HEAD |
| `--progress`、`--stats` | 将进度、DNS 和测速阶段耗时、去重 IP 数与缓存命中数写入标准错误 |
| `--format table\|json\|hosts` | 表格、JSON 或 hosts 片段。未开启测速时 hosts 取首个 IPv4 或 IPv6。开启测速后只选 IPv4 |

查询存在未解析或没有通过所选检查的域名时，仍输出其余结果并返回 1。JSON 中的 fastest_ipv4 按综合排名选择，可能与单次延迟最低的地址不同。

## 更新与恢复 hosts

```text
dns-query preview --preset github --diff
dns-query apply --preset github
dns-query status
dns-query remove
dns-query restore
```

- `preview` 始终只读 hosts，带 `-y` 也不会写入。默认展示合并后的管理区块，`--diff` 展示差异。
- `apply` 默认校验 TLS。无参数或只指定 github.com、www.github.com 时自动扩展 GitHub 预设。仅处理一个域名可使用 `--from-file`。快速模式默认探测 1 次，仍校验证书。ssh.github.com 等非 TLS 服务可能被跳过。
- 更新成功的域名会从管理区块外的冲突行中移除，同一行的其他别名和注释保留。未请求或失败的域名保留原映射。所有域名失败时返回 1，部分成功时只写入成功项。仅当所有 TCP 探测失败时，显式传入 `--force` 会使用首个未经验证的 DNS 地址。此选项不会覆盖已发生的证书或 HTTPS 校验失败。
- 映射未变时跳过备份、写入和刷新。标记缺失一侧、重复、乱序时停止。使用同目录临时文件替换，无法替换的挂载点可能写入失败。
- Windows 修改系统 hosts 需管理员权限，Ubuntu 需相应写权限或 sudo。用 `--hosts-file` 指向已有普通文件可隔离测试。自定义文件不会触发系统 DNS 缓存刷新。
- `remove` 只删除管理区块。恢复被替换的区块外映射需用 `restore`，它会覆盖整个文件，优先恢复首次备份 .dns-query.orig，缺失时使用上次备份 .dns-query.bak。Windows 系统文件备份在 `%LOCALAPPDATA%\dns-query\hosts-backups`，其他文件在原文件旁。请用同一账户恢复。
- `apply`、`remove`、`restore` 默认需要确认，`-y` 跳过确认。

## 缓存与定时更新

SQLite 位于 Windows 的 LOCALAPPDATA 或 Ubuntu 的 XDG_CACHE_HOME（默认 ~/.cache）下的 dns-query 目录。DNS 按 TTL 最长缓存 300 秒，失败 15 秒，测速成功样本 60 秒，解析器响应表现 300 秒。OS 解析、TLS 和 HTTPS 不复用旧验证结果。缓存按本机出口地址隔离，同地址切换网络或 VPN 后可加 `--refresh` 强制刷新。用 `--no-cache` 禁止读写。

定时更新默认关闭。使用仅管理员可修改的项目目录，先手动预览。Windows 任务计划程序可设置每日触发，以同一账户及最高权限运行 `cmd.exe`，参数示例为 `/d /c C:\Tools\dns_query\dns-query.cmd apply --preset github --refresh -y`。Ubuntu 可将以下示例加入 root 的 crontab，按本机实际路径修改。

```cron
15 7 * * * /bin/sh /opt/dns_query/dns-query apply --preset github --refresh -y
```

## 开发与验收

首次启动后在仓库根目录运行离线测试。

```powershell
.\.runtime\windows-3.12.16\python\python.exe -S -m unittest discover -s tests -v
```

已有 Python、pip 和 setuptools 68+ 的开发环境可以执行 `python -m pip install --no-index --find-links vendor --no-build-isolation .` 安装命令行入口。普通使用无需构建。Windows CI 在 push 和 PR 上运行，Ubuntu 作业仅手动选择时运行。详见 [Windows 11 验收记录](ACCEPTANCE.md)。
