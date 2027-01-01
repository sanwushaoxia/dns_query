# 离线运行依赖

两个压缩包均为 [Astral python-build-standalone 20261215](https://github.com/astral-sh/python-build-standalone/releases/tag/20261215) 的原始发布文件，已对照该版本 SHA256SUMS 核对。文件仅改名，解释器和第三方许可证保留在包内。

| 本地文件 | 上游文件 |
| --- | --- |
| pc-windows-msvc.tar.gz | cpython-3.12.16+20261215-x86_64-pc-windows-msvc-install_only_stripped.tar.gz |
| unknown-linux-gnu.tar.gz | cpython-3.12.16+20261215-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz |
| dnspython-2.8.0-py3-none-any.whl | [dnspython 2.8.0](https://pypi.org/project/dnspython/2.8.0/)，许可证见 wheel 中的 dist-info/licenses/LICENSE |

更新时请同步修改启动脚本中的版本目录、SHA256SUMS、requirements.txt、pyproject.toml 及 src/__init__.py。本项目仅需 dnspython 基础功能，DoH 使用标准库访问 JSON 接口。
