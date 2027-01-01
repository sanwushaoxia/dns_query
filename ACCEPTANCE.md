# Windows 11 验收记录

2027-01-01，Windows 11 专业版 x64。按要求暂不验收 Ubuntu 和 Windows 10。没有修改系统 hosts、清空系统 DNS 缓存、注册任务或触发远程 CI。

## 功能验证

| 范围 | 实测 |
| --- | --- |
| 独立启动 | 复制到带空格的新目录，PATH 仅保留 Windows System32。启动器本地解压 CPython 3.12.16，禁用 site 加载，dnspython 从 vendor 的 wheel 导入。未禁用机器网络，启动无需下载 |
| 离线测试 | 19 项通过，覆盖双栈早停、严格模式、DNS 时间预算、缓存、IP 过滤、去重、排序、TLS 回退、预览不写入、异常标记、别名、BOM、增量更新及恢复 |
| 真实网络 | api.github.com 严格多源查询及 TLS 验证通过，HTTPS HEAD 检查通过。不同服务和网络的结果可能不同 |
| 临时 hosts | preview -y --diff 后哈希未变，apply 后 status 正常，重复 apply 显示 unchanged，remove 和 restore 成功，恢复后 SHA256 与原文件一致。未测试系统目录 ACL、管理员写入或系统缓存刷新 |
| 代码和打包 | Ruff 检查及格式检查通过。使用本机已有构建工具离线安装，可读取 34 个预设域名 |

## 网络耗时对比

在同一台机器上先跑改动前的源码副本，再跑新版。使用下方命令，两个版本均为每个候选 IP 三次 TCP 探测。新版额外使用 --no-cache，耗时包含进程启动和退出，不含首次解压。每轮各执行一次。

```text
python -m src --preset github --fast --fastest --ipv4-only --format hosts -o result.hosts
```

| 轮次 | 原版耗时 | 新版耗时 | 原版输出映射 | 新版输出映射 |
| --- | ---: | ---: | ---: | ---: |
| 首轮，原版使用本机 Python 3.14.7，新版使用内置环境 | 77.75 s | 6.65 s | 33 | 31 |
| 两版都使用 CPython 3.12.16 和 dnspython 2.8.0 | 71.98 s | 6.60 s | 33 | 30 |

同环境一轮中，新版共探测 20 个不同的 IPv4，DNS 阶段约 0.12 秒，探测阶段约 6.02 秒。新版跳过 github.com、gist.github.com、assets-cdn.github.com、github.global.ssl.fastly.net。原版只跳过 assets-cdn.github.com，TCP 全失败仍会输出首个地址。表中输出数不能当作可用站点数。快速模式只取首个有效 DNS 回答，网络、路由和候选 IP 会变，耗时没有固定保证。

另一次使用默认 TLS 策略执行 GitHub 预设 preview --refresh，34 个域名中选出 28 个映射，另外 6 个跳过。DNS 阶段 3.25 秒，探测与验证阶段 18.88 秒。建议实际写入前使用 preview --diff 检查变更。
