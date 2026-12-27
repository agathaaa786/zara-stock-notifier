import json
import platform
import smtplib
import subprocess
import urllib.request
from email.message import EmailMessage
from typing import Dict, List


def send_desktop_notification(title: str, message: str) -> str:
    system = platform.system()
    try:
        if system == "Darwin":
            escaped_msg = message.replace('"', '\\"')
            escaped_title = title.replace('"', '\\"')
            subprocess.run(
                [
                    "osascript",
                    "-e",
                    f'display notification "{escaped_msg}" with title "{escaped_title}" sound name "Glass"',
                ],
                check=True,
                timeout=5,
            )
            return "Desktop notification sent (macOS)"
        elif system == "Linux":
            subprocess.run(["notify-send", title, message], check=True, timeout=5)
            return "Desktop notification sent (Linux)"
        elif system == "Windows":
            ps_script = (
                "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null;"
                "$template = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02);"
                f"$template.GetElementsByTagName('text')[0].AppendChild($template.CreateTextNode('{title}')) > $null;"
                f"$template.GetElementsByTagName('text')[1].AppendChild($template.CreateTextNode('{message}')) > $null;"
                "$toast = [Windows.UI.Notifications.ToastNotification]::new($template);"
                "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('Zara Stock Notifier').Show($toast);"
            )
            subprocess.run(["powershell", "-Command", ps_script], check=True, timeout=8)
            return "Desktop notification sent (Windows)"
        return f"Desktop notification not supported on {system}"
    except Exception as exc:
        return f"Desktop notification failed: {exc}"


def send_ntfy_notification(server: str, topic: str, title: str, message: str, click_url: str) -> str:
    if not topic.strip():
        return "ntfy skipped: no topic configured"
    url = f"{server.rstrip('/')}/{topic.strip()}"
    req = urllib.request.Request(
        url,
        data=message.encode("utf-8"),
        headers={
            "Title": title,
            "Priority": "high",
            "Tags": "shopping_bags,bell",
            "Click": click_url,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return f"ntfy sent (HTTP {resp.status})"
    except Exception as exc:
        return f"ntfy failed: {exc}"


def send_webhook_notification(webhook_url: str, title: str, message: str, product_url: str) -> str:
    if not webhook_url.strip():
        return "Webhook skipped: no URL configured"
    payload = {
        "content": f"**{title}**\n{message}\n{product_url}",
        "text": f"*{title}*\n{message}\n{product_url}",
    }
    req = urllib.request.Request(
        webhook_url.strip(),
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "ZaraStockNotifier/1.0"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return f"Webhook sent (HTTP {resp.status})"
    except Exception as exc:
        return f"Webhook failed: {exc}"


def send_email_notification(email_cfg: Dict, title: str, message: str, product_url: str) -> str:
    username = email_cfg.get("username", "").strip()
    password = email_cfg.get("password", "").strip()
    to_email = email_cfg.get("to_email", "").strip() or username
    host = email_cfg.get("smtp_host", "smtp.gmail.com").strip()
    port = int(email_cfg.get("smtp_port", 587))

    if not username or not password or not to_email:
        return "Email skipped: missing SMTP credentials"

    msg = EmailMessage()
    msg["Subject"] = title
    msg["From"] = username
    msg["To"] = to_email
    msg.set_content(f"{message}\n\nBuy now: {product_url}\n")

    try:
        with smtplib.SMTP(host, port, timeout=15) as server:
            server.starttls()
            server.login(username, password)
            server.send_message(msg)
        return f"Email sent to {to_email}"
    except Exception as exc:
        return f"Email failed: {exc}"


def dispatch_notifications(config: Dict, title: str, message: str, product_url: str) -> List[str]:
    results: List[str] = []
    notif_cfg = config.get("notifications", {})

    if notif_cfg.get("desktop", {}).get("enabled"):
        results.append(send_desktop_notification(title, message))

    ntfy_cfg = notif_cfg.get("ntfy", {})
    if ntfy_cfg.get("enabled"):
        results.append(
            send_ntfy_notification(
                ntfy_cfg.get("server", "https://ntfy.sh"),
                ntfy_cfg.get("topic", ""),
                title,
                message,
                product_url,
            )
        )

    webhook_cfg = notif_cfg.get("webhook", {})
    if webhook_cfg.get("enabled"):
        results.append(send_webhook_notification(webhook_cfg.get("url", ""), title, message, product_url))

    email_cfg = notif_cfg.get("email", {})
    if email_cfg.get("enabled"):
        results.append(send_email_notification(email_cfg, title, message, product_url))

    if not results:
        results.append("No notification channels enabled.")
    return results
