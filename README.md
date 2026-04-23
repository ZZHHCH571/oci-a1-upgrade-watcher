# OCI A1 Flex Upgrade Watcher

用于持续尝试把指定 OCI 实例升级到目标 `OCPU / Memory`，成功后通过 Telegram 发送通知。

## 说明

我最开始参考和使用过 [lemoex/oci-help](https://github.com/lemoex/oci-help) 这个项目来处理 OCI 实例相关操作。后来因为我自己更需要“自动升配 + 成功后通知”这一类流程，所以在 AI 辅助下反复沟通和修改，整理出了当前这个脚本版本。

这个脚本最终放到 VPS 上持续运行，实测从 `1C4G` 升级到 `2C12G` 大约用了 1 小时。

这也是我第一次把项目整理后公开发到 GitHub，整体更偏向实战记录和可复用脚本，不算完整产品。你可以自行取用和修改，但建议先审查配置、理解逻辑后再运行。本项目仅供参考。

## 功能

- 查询实例当前规格和状态
- 反复尝试提交升配请求
- 在实例停到 `STOPPED` 且规格已到位时自动补发 `START`
- 只在确认 `RUNNING + 目标规格` 后才判定成功
- 成功后发送 Telegram 通知

## 文件

- `upgrade_oci.py`：主脚本
- `oci-upgrade.service`：Ubuntu `systemd` 服务文件
- `.env.example`：环境变量模板

## 环境变量

复制 `.env.example` 为 `.env`，填入真实参数：

- `OCI_USER_OCID`
- `OCI_FINGERPRINT`
- `OCI_TENANCY_OCID`
- `OCI_REGION`
- `OCI_KEY_FILE`
- `OCI_INSTANCE_ID`
- `TARGET_OCPUS`
- `TARGET_MEMORY_GBS`
- `POLL_INTERVAL_SECONDS`
- `WAIT_TIMEOUT_SECONDS`
- `RETRY_INTERVAL_SECONDS`
- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_CHAT_ID`

## 本地运行

```bash
cp .env.example .env
python3 -m venv .venv
. .venv/bin/activate
pip install -U pip oci
set -a
. ./.env
set +a
python upgrade_oci.py
```

## Ubuntu 后台运行

```bash
sudo cp oci-upgrade.service /etc/systemd/system/oci-upgrade.service
sudo systemctl daemon-reload
sudo systemctl enable --now oci-upgrade
```

查看状态：

```bash
systemctl status oci-upgrade --no-pager
```

查看日志：

```bash
journalctl -u oci-upgrade -f
```

## 不要提交到 GitHub

- `.env`
- `key.pem`
- 任何 `*.pem` / `*.key`
- 任何真实 token、真实 OCID、真实指纹

## 工作流程

1. 读取环境变量
2. 查询实例当前规格
3. 如果还没到目标规格，提交升配请求
4. 轮询实例状态
5. 看到 `RUNNING + 目标规格` 后发送 Telegram 通知并退出
