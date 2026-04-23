# OCI A1 Flex Upgrade Watcher

用于持续尝试把指定 OCI 实例升级到目标 `OCPU / Memory`，并在成功后通过 Telegram 发送通知。

## 文件说明

- `upgrade_oci.py`: 主脚本
- `oci-upgrade.service`: `systemd` 服务文件
- `.env.example`: 环境变量示例

## 使用方式

1. 复制 `.env.example` 为 `.env`
2. 填入真实 OCI 和 Telegram 参数
3. 准备 `key.pem`
4. 安装依赖

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -U pip oci
```

5. 运行脚本

```bash
. .venv/bin/activate
set -a
. ./.env
set +a
python upgrade_oci.py
```

## systemd

```bash
sudo cp oci-upgrade.service /etc/systemd/system/oci-upgrade.service
sudo systemctl daemon-reload
sudo systemctl enable --now oci-upgrade
```

## 不要提交到 GitHub 的文件

- `.env`
- `key.pem`
- 任何真实 token、OCID、指纹、私钥
