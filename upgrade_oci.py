import os
import time
import urllib.parse
import urllib.request
from datetime import datetime

import oci


SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
TARGET_OCPUS = float(os.getenv("TARGET_OCPUS", "2"))
TARGET_MEMORY_GBS = float(os.getenv("TARGET_MEMORY_GBS", "12"))
POLL_INTERVAL_SECONDS = int(os.getenv("POLL_INTERVAL_SECONDS", "15"))
WAIT_TIMEOUT_SECONDS = int(os.getenv("WAIT_TIMEOUT_SECONDS", "900"))
RETRY_INTERVAL_SECONDS = int(os.getenv("RETRY_INTERVAL_SECONDS", "15"))
SUCCESS_MARKER_FILE = os.path.join(
    SCRIPT_DIR,
    f".success-notified-{int(TARGET_OCPUS)}c-{int(TARGET_MEMORY_GBS)}g"
)


def require_env(name):
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"缺少环境变量: {name}")
    return value


def build_oci_config():
    key_file = os.getenv("OCI_KEY_FILE", "").strip()
    if not key_file:
        key_file = os.path.join(SCRIPT_DIR, "key.pem")

    return {
        "user": require_env("OCI_USER_OCID"),
        "fingerprint": require_env("OCI_FINGERPRINT"),
        "tenancy": require_env("OCI_TENANCY_OCID"),
        "region": os.getenv("OCI_REGION", "ap-chuncheon-1").strip(),
        "key_file": key_file
    }


instance_id = require_env("OCI_INSTANCE_ID")
config = build_oci_config()


try:
    compute_client = oci.core.ComputeClient(config, timeout=90)
    print("[OK] API 连接初始化成功")
except Exception as e:
    print(f"[ERROR] 初始化失败，请检查配置文件: {e}")
    raise SystemExit(1)


def notify_telegram(message):
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not bot_token or not chat_id:
        print("[INFO] 未配置 Telegram 通知，跳过发送。")
        return False

    payload = urllib.parse.urlencode(
        {
            "chat_id": chat_id,
            "text": message
        }
    ).encode("utf-8")
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"

    try:
        with urllib.request.urlopen(url, data=payload, timeout=10) as response:
            response.read()
        print("[OK] Telegram 通知已发送")
        return True
    except Exception as e:
        print(f"[WARN] Telegram 通知发送失败: {str(e)[:100]}")
        return False


def clear_success_marker():
    if os.path.exists(SUCCESS_MARKER_FILE):
        os.remove(SUCCESS_MARKER_FILE)


def maybe_notify_success(instance, source):
    if os.path.exists(SUCCESS_MARKER_FILE):
        print("[INFO] 成功通知已发送过，跳过重复发送。")
        return

    message = (
        "OCI 升级成功\n"
        f"来源: {source}\n"
        f"实例: {instance.display_name}\n"
        f"OCID: {instance_id}\n"
        f"规格: {int(TARGET_OCPUS)}C {int(TARGET_MEMORY_GBS)}G\n"
        "状态: RUNNING"
    )

    if notify_telegram(message):
        with open(SUCCESS_MARKER_FILE, "w", encoding="utf-8") as marker:
            marker.write(datetime.now().isoformat())


def is_target_shape(ocpus, memory_in_gbs):
    return float(ocpus or 0) == TARGET_OCPUS and float(memory_in_gbs or 0) == TARGET_MEMORY_GBS


def attempt_upgrade():
    update_details = oci.core.models.UpdateInstanceDetails(
        shape_config=oci.core.models.UpdateInstanceShapeConfigDetails(
            ocpus=TARGET_OCPUS,
            memory_in_gbs=TARGET_MEMORY_GBS
        )
    )

    try:
        instance = compute_client.get_instance(instance_id).data
        current_ocpus = getattr(instance.shape_config, "ocpus", None)
        current_memory = getattr(instance.shape_config, "memory_in_gbs", None)
        shape_ready = is_target_shape(current_ocpus, current_memory)

        print(
            f"当前实例状态：{instance.lifecycle_state} / "
            f"{current_ocpus}C {current_memory}G"
        )

        if not (instance.lifecycle_state == "RUNNING" and shape_ready):
            clear_success_marker()

        if instance.lifecycle_state == "RUNNING" and shape_ready:
            maybe_notify_success(instance, "启动检测")
            print("[OK] 实例已经是目标配置，无需重复升级。")
            return True

        start_requested = False
        if instance.lifecycle_state == "STOPPED" and shape_ready:
            print("[INFO] 实例规格已到目标值，但当前是 STOPPED，正在尝试开机...")
            compute_client.instance_action(instance_id, "START")
            start_requested = True
        else:
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            print(f"[{now_str}] 正在请求 {int(TARGET_OCPUS)}C {int(TARGET_MEMORY_GBS)}G 资源...")
            compute_client.update_instance(instance_id, update_details)
            print("[INFO] 更新请求已提交，开始等待实例真正完成变更...")

        deadline = time.time() + WAIT_TIMEOUT_SECONDS
        while time.time() < deadline:
            instance = compute_client.get_instance(instance_id).data
            current_ocpus = getattr(instance.shape_config, "ocpus", None)
            current_memory = getattr(instance.shape_config, "memory_in_gbs", None)
            state = instance.lifecycle_state
            shape_ready = is_target_shape(current_ocpus, current_memory)

            print(f"   状态检查：{state} / {current_ocpus}C {current_memory}G")

            if state == "RUNNING" and shape_ready:
                maybe_notify_success(instance, "轮询确认")
                print("[OK] 实例已成功变更为目标配置并恢复运行。")
                return True

            if state == "STOPPED" and shape_ready and not start_requested:
                print("[WARN] 实例已变更到目标规格，但停在 STOPPED，正在补发 START...")
                compute_client.instance_action(instance_id, "START")
                start_requested = True

            time.sleep(POLL_INTERVAL_SECONDS)

        print("[WARN] 更新请求已提交，但等待超时，稍后继续重试。")
        return False

    except oci.exceptions.ServiceError as e:
        if "Out of host capacity" in e.message:
            print("[INFO] 机房暂时没货 (Out of capacity)，继续排队...")
        elif e.status == 429:
            print("[WARN] 请求太频繁，正在自动降低频率...")
            time.sleep(30)
        else:
            print(f"[ERROR] 服务器返回错误: {e.message}")
        return False

    except Exception as e:
        error_msg = str(e)
        if "Read timed out" in error_msg:
            print("[INFO] 网络连接超时，不影响，继续尝试...")
        else:
            print(f"[WARN] 网络抖动: {error_msg[:100]}...")
        return False


if __name__ == "__main__":
    print(
        f"[START] 刷机脚本已启动，目标："
        f"{config['region']} {int(TARGET_OCPUS)}C {int(TARGET_MEMORY_GBS)}G"
    )
    print("按下 Ctrl + C 可以停止脚本")

    while True:
        success = attempt_upgrade()
        if success:
            break
        time.sleep(RETRY_INTERVAL_SECONDS)
