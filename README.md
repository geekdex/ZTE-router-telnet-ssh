# ZTE-router-telnet-ssh

**中文** | [English](README.en.md)

ZTE 中兴路由器 Telnet / SSH 持久化工具包

**已验证型号**：`SR7410`（问天 BE7200 Pro+）、`SR7420`（大问天 BE7200 MAX）、`SR7110`（晴天 BE5100 Pro+）、`SR7110_Black`（巡天 BE5100 Pro+ 黑色版）、`SR7310`（问天 BE6800 Pro+）。  
**特性**：全离线、多机型密钥自动识别、零日志、幂等可重跑、开机静默自启。其他型号欢迎提 Issue / PR。

验证记录：

| 日期         | 型号     | 固件版本                              | 验证说明                                                                                                         | 来源                                                                                                                                                                              |
| :----------- | :------- | :------------------------------------ | :--------------------------------------------------------------------------------------------------------------- | :-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 初期版本     | `SR7410` | `V1.0.0.8B1.8000` / `V1.0.0.8B2.8000` | 作者实测通过                                                                                                     | 作者                                                                                                                                                                              |
| `2026.12.05` | `SR7420` | `V1.0.0.2B4.8000`                     | 验证通过                                                                                                         | [@tesssar](https://github.com/tesssar) · [Issue #1](https://github.com/geekdex/ZTE-router-telnet-ssh/issues/1) / [PR #2](https://github.com/geekdex/ZTE-router-telnet-ssh/pull/2) |
| `2026.12.17` | `SR7110` | `V1.0.0.4B8.8000`                     | 全流程与重启后 `verify-ssh` 通过；恢复原厂 `config.bin` 关 Telnet 后 SSH/Mesh/后台正常（`/Plugin` 约 24MB 可用） | [@hrzg-gh](https://github.com/hrzg-gh) · [Issue #3](https://github.com/geekdex/ZTE-router-telnet-ssh/issues/3)                                                                    |
| `2026.12.18` | `SR7420` | `V1.0.0.3B6.8000`                     | 系统内升级后完整保留 Telnet 解锁、SSH 与 AdGuard Home                                                            | [@tesssar](https://github.com/tesssar) · [PR #4](https://github.com/geekdex/ZTE-router-telnet-ssh/pull/4)                                                                         |
| `2026.12.24` | `SR7310` | `V1.0.0.4B8.8000` | 复用 SR7110 密钥，Telnet + SSH + 开机自启全流程与重启后 `verify-ssh` 通过；无需 `DLSPEEDPLUGIN.Enable` 适配 | [@xedema-x](https://github.com/xedema-x) · [Issue #5](https://github.com/geekdex/ZTE-router-telnet-ssh/issues/5) |
| `2026.12.25` | `SR7110_Black` | `V1.0.0.4B8.8000` | 巡天 BE5100 Pro+ 黑色版复用 SR7110 密钥；恢复出厂后重装全流程与重启后 `verify-ssh` 通过 | [@xedema-x](https://github.com/xedema-x) · [Issue #7](https://github.com/geekdex/ZTE-router-telnet-ssh/issues/7) |

---

> **免责声明**：本项目为业余开源工具，由社区网友共同维护，仅限合法授权的自有设备学习与研究。项目按“原样（AS IS）”提供，无任何担保或技术支持，与中兴（ZTE）及任何运营商均无关联。因使用本项目引发的任何设备损坏、数据丢失、违反厂商/运营商条款或法律风险，均由使用者自行承担；操作前请务必备份原厂配置。

---

## 路由器第三方应用

完成本项目的 SSH 持久化后，可以直接部署基于原厂固件运行的第三方扩展应用（不刷机、不改只读根分区）：

- **[uniproxy](https://github.com/geekdex/uniproxy)**：面向通用 Linux 与路由器的极致轻量透明分流代理。内置仅限内网访问的 Web 管理面板（支持多域名分组独立指定出口、一键测速排序与一键开关透明代理），未匹配域名 100% 走原厂 FFE 硬件高速转发。

---

## 关键原理与设计要点

- **Telnet 解锁与机型识别**：`config.bin` 为无外层机型头的 Type 4（AES-256-CBC）密文。默认按 `devices/*.json` 的 `order` 顺序轮询（`SR7410`/`SR7420` 优先，其次 `SR7110`），以**解压 + 双 CRC32 + 长度 + XML 校验**确认匹配密钥，再做原文件/修改文件双向往返校验；也可用 `--model` 显式指定。仅将 `TS_Enable`、`Lan_Enable` 置 1（保持 `Wan_Enable=0`）。
- **独立运行时**：部署预编译 **Dropbear 2025.89 + Glibc 2.27** 到 `/Plugin/sr7410-ssh`（为兼容已部署设备保留该路径），挂载独立 `devpts`，不改只读根分区。
- **目录结构**：核心逻辑在 `core/`，机型密钥独立放在 `devices/*.json`（新增机型只需加一个 JSON 文件）；入口为 `manage.py`。
- **开机自启**：Hook `/Plugin/dlspeed_rt/dlspeed_monitor.sh`。该脚本仅在 `DLSPEEDPLUGIN.Enable = 1` 时由 `dlspeedplugind` 拉起，解锁配置时会自动置 1（已为 1 不动，无此表跳过）。
- **UID 0 账号**：实际为 **`Z500_w9bZ`**（9 位，末尾大写 `Z`；BusyBox `ls -l` 会截断显示为 8 位）。
- **零日志 & 幂等**：Dropbear 日志丢弃至 `/dev/null`，无轮询脚本；支持重复执行，缺前置步骤会自动阻断提示。

---

## 离线文件与写入路径

### 1 预置离线包 (`packages/`)

- `dropbear_2025.89-1_aarch64-3.10.ipk` / `libc_2.27-12_aarch64-3.10.ipk` 等共 6 个官方归档包
- `ssh-runtime.tar.gz`：已预先重定位完成的纯净二进制独立运行时（~943 KB，免编译免联网）

### 2 路由器写入清单

| 目标路径 (路由器内)                     |  权限  | 说明                                                   |
| :-------------------------------------- | :----: | :----------------------------------------------------- |
| `/Plugin/sr7410-ssh/`                   | `0700` | SSH 持久化根目录（存放 Dropbear 主程序、依赖库及密钥） |
| `/Plugin/sr7410-ssh/authorized_keys`    | `0600` | 客户端 SSH 免密公钥白名单                              |
| `/Plugin/sr7410-ssh/autostart.enabled`  | `0600` | 开机自启生效开关标志                                   |
| `/Plugin/dlspeed_rt/dlspeed_monitor.sh` | `0755` | 注入自启 Hook 的监控脚本                               |
| `/var/sr7410-ssh/dropbear.pid`          | `0600` | Dropbear 运行 PID（仅存内存 RAM）                      |

---

## 快速上手流程

### 步骤 0：环境准备（推荐 `uv`）

```bash
# 方式 A：使用 uv（推荐，免手动激活虚拟环境）
uv sync

# 方式 B：传统 pip
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

---

### 步骤 1：导出配置并解锁 Telnet

1. 登录路由器后台（如 `http://192.168.0.1`），进入【管理】 → 【配置管理】 → 【备份配置】，下载保存为 `config.bin`。
2. 运行解密与配置生成命令：
   ```bash
   uv run manage.py unlock-telnet config.bin
   # 若需显式指定机型密钥：uv run manage.py unlock-telnet --model sr7110 config.bin
   # 若使用传统 pip 环境：python3 manage.py unlock-telnet config.bin
   ```
   _脚本会自动匹配机型密钥（`SR7410`/`SR7420`/`SR7110`）、识别内网 IP 与 Telnet 账号密码，并在 `private/telnet/` 下生成待恢复配置。_

---

### 步骤 2：在后台恢复配置开启 Telnet

1. 回到路由器后台：【管理】 → 【配置管理】 → 【恢复配置】。
2. 选择上传刚生成的 `private/telnet/config-telnet-lan-only.bin`。
3. 点击“恢复配置”，等待路由器自动重启（约 1 分钟）。

---

### 步骤 3：一键部署 Dropbear SSH

本地生成密钥（若已有 `~/.ssh/sr7410_ed25519` 或 `~/.ssh/id_ed25519` 可跳过）：

```bash
ssh-keygen -t ed25519 -f ~/.ssh/sr7410_ed25519
```

执行安装（自动加载步骤 1 提取的密码并自动识别本地公钥）：

```bash
uv run manage.py install-ssh --host 192.168.0.1
# 若路由器修改过后台 IP，替换为实际 IP 即可（如 --host 192.168.1.1）
```

---

### 步骤 4：启用开机自启

```bash
uv run manage.py enable-autostart --host 192.168.0.1
```

_提示 `Autostart enabled` 即代表自启 Hook 已成功固化到闪存。_

---

### 步骤 5：免密登录

将以下配置添加至你的 `~/.ssh/config`（电脑或同局域网 Armbian 等）：

```ssh-config
Host sr7410
  HostName 192.168.0.1
  Port 22
  User Z500_w9bZ
  IdentityFile ~/.ssh/sr7410_ed25519
  IdentitiesOnly yes
  PasswordAuthentication no
```

执行登录：

```bash
chmod 600 ~/.ssh/sr7410_ed25519
ssh sr7410
```

秒进路由器超级管理员终端！

---

## 常用维护指令

所有命令均使用 `uv run manage.py` 执行（传统环境替换为 `python3 manage.py`）：

- **连通性校验**：
  ```bash
  uv run manage.py verify-ssh
  ```
- **查看状态**：
  ```bash
  uv run manage.py status --host 192.168.0.1
  ```
- **备用 Telnet 手动连接**：
  ```bash
  telnet 192.168.0.1
  # 账号: root / 密码: abc123!@#
  ```
- **前台交互式调试（若遇到异常）**：
  ```sh
  /Plugin/sr7410-ssh/sbin/dropbear -F -E -s -D /Plugin/sr7410-ssh -p 22
  ```
- **彻底卸载 SSH**：
  ```bash
  uv run manage.py uninstall-ssh --host 192.168.0.1
  ```

---

## 开源协议

本项目基于 **[MIT License](https://opensource.org/licenses/MIT)** 开源（集成的第三方开源软件包如 Dropbear、Entware Glibc 等遵循其各自原许可协议）：免费使用、修改与分发，按“现状（AS IS）”提供，不附带任何担保。
