# GNSS 星历自动同步工具

面向 GNSS / A-GPS 实验室测试的广播星历自动下载、校验和 GPS 格式转换工具。适用于 GSS7000 等卫星信号模拟器测试前的星历准备，也支持通过局域网共享向测试主控提供数据。

当前版本：**v0.2.0** | Python 3.11 · PySide6 · uv · Windows x64

[软件下载](https://github.com/yunfei00/gnss-ephemeris-sync/releases) | [构建记录](https://github.com/yunfei00/gnss-ephemeris-sync/actions) | [问题反馈](https://github.com/yunfei00/gnss-ephemeris-sync/issues)

## 1. 主要功能

- 定时同步 BKG 广播星历，默认每 30 分钟执行一次，可配置 5–1440 分钟。
- 按 UTC 日期查找当天文件，当天无候选文件时尝试前一天。
- 支持 gzip 解压、RINEX 2/3 导航数据解析、GPS 星历提取及 RINEX 2.11 输出。
- 检查 GPS 健康状态及 TOC/TOE 时效，至少 8 颗不同的有效 GPS 卫星才更新最新文件。
- 保留原始文件及转换结果；同名文件更新，不额外创建内容版本目录。
- 支持手动同步、取消、运行日志、打开目录、托盘及配置持久化。
- 支持自定义代理、Windows 注册表代理、环境变量代理、直接连接及自动选择。
- 支持系统 CA、自定义 PEM CA 和显式关闭证书验证。
- 提供 Windows EXE 和 ZIP 自动打包发布流程。

## 2. 安装与快速开始

从 [Releases](https://github.com/yunfei00/gnss-ephemeris-sync/releases) 下载对应版本的 Windows x64 EXE 或 ZIP，例如：

- `gnss-ephemeris-sync-v0.2.0-windows-x64.exe`
- `gnss-ephemeris-sync-v0.2.0-windows-x64.zip`

ZIP 解压后运行 EXE，无需单独安装 Python。以实际 Release 中成功生成的资产为准。

1. 打开软件，进入「系统设置」。
2. 星历 URL 默认使用下方 BKG 地址。
3. 选择本地保存目录，例如 `D:\GNSS\Ephemeris`。
4. 设置同步周期，启用自动同步。
5. 根据网络环境进入「网络与代理」配置代理。
6. 保存配置，在运行总览点击「立即同步」。
7. 检查同步结果、有效 GPS 卫星数量和最新文件。

默认数据源：

```text
https://igs.bkg.bund.de/root_ftp/IGS/BRDC/
```

界面显示北京时间（UTC+8），远程日期目录使用 UTC。退出程序将停止自动同步；需要持续运行时可最小化到托盘。

## 3. 网络与代理

| 模式 | 说明 |
| --- | --- |
| 自动检测 | 自定义代理（如配置）→ Windows 系统代理 → 环境变量代理 → 允许时直连 |
| 自定义代理 | 指定 HTTP(S) 代理地址，例如 http://proxy.example:8080 |
| Windows 系统代理 | 独立读取 Windows 用户注册表中的手动代理 |
| 环境变量代理 | 读取 HTTP_PROXY、HTTPS_PROXY、ALL_PROXY、NO_PROXY |
| 直接连接 | 不使用代理 |

自动模式在同一次同步中优先复用成功的代理；手动模式不切换到其他来源。默认不允许自动直连，家庭网络可选择直接连接或启用自动直连选项。

认证设置：

- 自动 / NTLM：Windows 原生 WinHTTP 路径尝试集成认证；依赖当前用户权限及代理策略。
- Basic：自定义代理填写用户名及密码，密码通过 keyring 保存，不写入 JSON 配置。
- 环境变量代理可使用其自身配置的认证信息。
- PAC 自动代理未纳入 v0.2.0 范围。
- 当前 WinHTTP 路径使用系统 CA；自定义 CA 或关闭验证时不支持该 NTLM 路径。企业 NTLM 实际握手和打包兼容性需现场验证。

软件不会修改系统代理或环境变量。相同代理地址不代表不同电脑具有相同访问权限；不得使用本工具绕过企业访问控制。

### SSL 证书

默认验证证书。公司代理使用内部 CA 时，优先由 IT 安装受信任根证书，或在系统设置选择授权的 PEM CA 文件。关闭验证存在中间人攻击风险，仅限经授权的隔离测试环境；软件不会因认证失败自动关闭验证。

## 4. 输出目录

```text
Ephemeris/
├── raw/
│   └── 2026/336/       # 原始文件，按远程年/年积日保存
├── processed/
│   └── 2026/336/       # GPS 转换结果
└── latest/
    ├── latest_gps.nav  # 固定名称，供自动化程序读取
    ├── brdc3360.26n   # 示例：按星历历元命名
    └── manifest.json  # 最近成功更新的元数据
```

目录及文件名为示例，实际日期取决于数据源和星历历元。原始及转换文件可能在校验失败时仍保留；只有通过有效性门槛的数据才进入 latest。较旧历元不会覆盖较新文件。latest 中可能保留此前日期命名的文件，请以固定文件及 manifest 为准。

manifest 包含 source、raw_path、processed_path、raw_sha256、sha256、synced_at、recent_healthy_gps、latest_toc、rinex_filename 等字段。

单个输出文件采用临时文件替换方式写入，但多个文件并非一个原子事务。读取端应核对 manifest 中的 SHA-256，并在不一致时重新读取。同步成功时间不等于星历有效时间；测试前仍需重新检查星历时效。

注意：当前历史保留设置并未完整覆盖 raw、processed、latest 目录的自动清理，请定期检查磁盘空间。

## 5. 公司实验室网络共享部署

当测试主控电脑没有外网权限时，推荐使用公司批准的 SMB 共享方式：

```text
BKG → A 电脑（有外网权限，定时同步）
             ↓
       latest 只读共享
             ↓
       B 电脑（GSS7000 测试主控）
```

A 电脑：

1. 保存目录设为 `D:\GNSS\Ephemeris`，启用自动同步。
2. 将 `D:\GNSS\Ephemeris\latest` 共享为 `GNSS_Ephemeris`。
3. 为 B 电脑的授权账号设置共享及 NTFS 只读权限。

B 电脑：

```cmd
net use Z: \\A电脑IP\GNSS_Ephemeris /persistent:yes
```

将 A电脑IP 替换为实际地址，也可直接访问 UNC 路径。测试开始前复制星历到本地，核对哈希、时效及有效 GPS 卫星数，再由主控加载到 GSS7000；共享不可达或星历过期时停止测试。仪表控制及场景加载不属于本工具功能，需由测试主控实现。

## 6. 命令行与源码开发

需要 Git、uv、Python 3.11。Windows 为主要部署平台，Ubuntu 用于跨平台 CI 测试。

```bash
git clone git@github.com:yunfei00/gnss-ephemeris-sync.git
cd gnss-ephemeris-sync
uv sync
uv run python main.py
```

单次同步、指定数据源和本地目录、重新处理已下载文件：

```powershell
uv run python main.py --once
uv run python main.py --once --url "https://igs.bkg.bund.de/root_ftp/IGS/BRDC/" --directory "D:\GNSS\Ephemeris"
uv run python main.py --reprocess "D:\GNSS\source.rnx.gz" --directory "D:\GNSS\Ephemeris"
```

配置默认保存在 Windows 的 `%APPDATA%\gnss-ephemeris-sync\config.json`，其他环境回退至用户目录下的 .config。CLI 单次同步使用已保存的网络设置。

## 7. 项目结构

| 文件 | 职责 |
| --- | --- |
| main.py | GUI / CLI 入口 |
| app/gui.py | 桌面界面、定时任务及日志 |
| app/config.py | 配置持久化 |
| app/providers.py | 数据源与文件发现 |
| app/downloader.py | 下载与临时文件处理 |
| app/tls.py | 网络请求、TLS 与代理路由 |
| app/proxy.py | 独立代理来源检测 |
| app/winhttp.py | Windows 原生网络传输 |
| app/rinex.py | 星历解析、校验与 GPS 转换 |
| app/sync.py | 同步、文件保存及元数据 |
| tests/ | 自动化测试 |
| .github/workflows/ | CI 与 Tag 发布 |

## 8. 测试、打包与发布

```bash
uv sync
uv run python -m compileall app main.py
uv run pytest
```

CI 覆盖 Windows 和 Ubuntu。维护者在 CI 通过、pyproject.toml 版本更新后，从 main 创建对应 Tag：

```bash
git switch main
git pull --ff-only origin main
git tag -a v0.2.0 -m "Release v0.2.0"
git push origin v0.2.0
```

以上为版本命名示例，已存在的 Tag 不应重复创建或覆盖。release.yml 在 v* Tag 推送时触发，校验项目版本、运行测试、打包 EXE/ZIP，并上传 GitHub Release。产物文件名包含 Tag 版本。

## 9. 常见问题

| 问题 | 排查方法 |
| --- | --- |
| HTTP 407 | 检查代理来源、认证方式、当前账号权限 |
| HTTP 403 | 联系 IT 确认目标网站及设备访问策略 |
| SSL certificate error | 检查系统 CA 或指定公司 PEM CA |
| 自动模式没有可用代理 | 检查代理配置；允许直连的家庭网络可启用直连 |
| 有效 GPS 不足 8 颗 | 检查数据源、星历时效及电脑时间 |
| 当天目录没有文件 | 检查 UTC 日期及服务器更新状态 |
| 部分文件处理失败 | 查看日志和 raw 原始文件，必要时使用 --reprocess |
| B 电脑不能访问外网 | 使用经授权的 A 电脑同步及只读网络共享 |
| EXE 未出现在 Release | 查看 Actions 中的打包及上传日志 |

## 10. 版本记录

- **v0.2.0**：新增代理管理、Windows 原生网络传输、Basic/NTLM 认证路径、代理配置及凭据存储。
- **v0.1.0**：初始版本，提供广播星历自动同步、GPS 转换、有效性校验、桌面界面及文件管理。

## 11. 使用边界

本工具用于实验室星历准备，不替代仪表厂商的格式兼容性验证或正式 GNSS 测试规范。当前时效判断采用保守的两小时窗口，GPS/UTC 转换使用固定 18 秒偏移；未来闰秒变化需要更新。实际仪表导入及企业代理认证需在目标环境验证。
