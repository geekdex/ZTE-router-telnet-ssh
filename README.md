# ZTE-router-telnet-ssh

ZTE 中兴路由器 Telnet / SSH 持久化工具包

**适用型号**：`SR7410`（问天 BE7200 Pro+）、`SR7420`（大问天 BE7200 MAX）均已验证，SoC: Sanechips `ZX279133` AArch64。  
**核心特性**：全离线运行时（免联网）、零日志无磨损、全流程幂等、防跳步阻断、开机静默自启。
**其他型号**: 请自行验证，欢迎提交 PR 补充！

可行性验证记录：
- `2026.12.18`: `SR7420` 问天 BE7200 MAX 系统内升级固件至 `V1.0.0.3B6.8000` 可以完整保留telnet解锁、SSH持久化环境，已安装的AdGuard Home也能继续正常运行。 由贡献者 [@tesssar](https://github.com/tesssar) 补充实现并验证
- `2026.12.05`: `SR7420` 问天 BE7200 MAX 的 `V1.0.0.2B4.8000` 由贡献者 [@tesssar](https://github.com/tesssar) 补充实现并验证
- `项目创建时`: `SR7410` 问天 BE 7200 Pro + 的 `V1.0.0.8B1.8000` 和 `V1.0.0.8B2.8000` 作者亲测成功

---

> **免责声明**：这是一个业余项目，风险自负，不提供任何担保。修改设备配置或开启底层权限可能违反厂商条款、运营商条款或当地法律法规。本项目不是商业产品，没有客服，也不提供任何担保；与中兴（ZTE）及任何运营商均无关联。操作前请自行备份原厂配置。

---

## 路由器第三方应用

完成本项目的 SSH 持久化后，可以直接部署基于原厂固件运行的第三方扩展应用（不刷机、不改只读根分区）：

- **[uniproxy](https://github.com/geekdex/uniproxy)**：面向通用 Linux 与路由器的极致轻量透明分流代理。内置仅限内网访问的 Web 管理面板（支持多域名分组独立指定出口、一键测速排序与一键开关透明代理），未匹配域名 100% 走原厂 FFE 硬件高速转发。

---

## 关键原理与设计要点

- **Telnet 解锁**：`config.bin` 使用标准 Type 4 格式（AES-256-CBC）加密，出厂内置账号 `root`，密码 `abc123!@#`。将 `TS_Enable` 与 `Lan_Enable` 置 1 即可开启内网 Telnet（自动自适应当前网关 IP）。
- **独立运行时**：原厂 libc 裁剪严重且缺少 PTY 支持。工具内置预编译重定位的 **Dropbear 2025.89 + Glibc 2.27** 独立运行时至 `/Plugin/sr7410-ssh`（JFFS2 持久闪存分区），挂载独立 devpts，不碰只读根分区。
- **开机自启**：利用 `/Plugin/dlspeed_rt/dlspeed_monitor.sh` 注入 Hook，开机由系统守护进程拉起 Dropbear。该链路依赖原厂测速插件 `dlspeedplugind` 启动 monitor，而 monitor 仅在配置项 `DLSPEEDPLUGIN.Enable = 1` 时被启动；因此工具在解锁配置时会确保该值为 1——原本为 1 不做改动，配置表不存在时跳过，为 0 时置 1，避免因该开关未开启导致重启后 Dropbear 不被拉起。
- **UID 0 超级用户**：系统实际最高权限账号名为 **`Z500_w9bZ`**（末尾含大写 Z，共 9 位；BusyBox `ls -l` 默认只截取显示前 8 位导致常被误写为 `Z500_w9b`）。
- **零日志设计**：Dropbear 使用 `-E` 将日志定向至 stderr 并由外部直接丢弃到 `/dev/null`，不生成磁盘/RAM 日志文件，无任何后台轮询休眠脚本，**长期运行 0 内存增长、0% CPU 空转**。
- **防呆与幂等**：支持任意重复执行，配置与公钥自动增量同步；未解锁 Telnet 或未安装前置依赖时自动阻断并提示。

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

1. 登录路由器后台（如 `http://192.168.0.1`），进入【管理】$\rightarrow$【配置管理】$\rightarrow$【备份配置】，下载保存为 `config.bin`。
2. 运行解密与配置生成命令：
   ```bash
   uv run manage.py unlock-telnet config.bin
   # 若使用传统 pip 环境：python3 manage.py unlock-telnet config.bin
   ```
   _脚本会自动识别当前内网 IP、Telnet 账号密码，并在 `private/telnet/` 下生成待恢复配置。_

---

### 步骤 2：在后台恢复配置开启 Telnet

1. 回到路由器后台：【管理】$\rightarrow$【配置管理】$\rightarrow$【恢复配置】。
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
  
