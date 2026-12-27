# Zara Restock Notifier

Monitors a Zara product page for a specific size (pre-configured for **Reversible Faux Fur Jacket**, size **S**) and sends you an instant notification when it comes back in stock.

## Features
- **Local Web Dashboard** (`http://127.0.0.1:8000` on your computer) + **CLI mode** (`--cli`)
- **Multiple Notification Channels**:
  - **Mobile/Web Push via [ntfy.sh](https://ntfy.sh)** (no account needed — install the ntfy app on iOS/Android and subscribe to your topic)
  - **Desktop OS Notifications** (macOS, Windows, Linux)
  - **Discord / Slack Webhooks**
  - **Email (SMTP)** (e.g., Gmail App Password)
- **Playwright Browser Check**: Uses a real Chromium browser to read Zara's live size availability.

## Setup (on your computer)

1. Make sure **Python 3.10+** is installed.
2. Open a terminal in the `zara-stock-notifier` folder and install Playwright:

```bash
pip install -r requirements.txt
playwright install chromium
```

3. Run the app:

```bash
python app.py
```

4. Open `http://127.0.0.1:8000` in your browser to view the dashboard, configure your preferred notification method (such as `ntfy.sh`, Desktop, Discord, or Email), and click **Test Notification** to verify it works.

### Terminal-only mode
If you prefer running without the web dashboard, edit `config.json` (created on first run from `config.example.json`) and run:

```bash
python app.py --cli
```
