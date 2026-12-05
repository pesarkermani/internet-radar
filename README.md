# Internet Radar

A borderless, always-on-top desktop widget that watches the services you care about: it pings them on a schedule and shows each one's status, latency and a mini history chart, plus an NTP-synced clock and your public IP.

![Python](https://img.shields.io/badge/python-3.10%2B-blue.svg)
![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20Linux%20%7C%20macOS-lightgrey.svg)
![License](https://img.shields.io/badge/license-MIT-blue.svg)

## Features

- Live ping for every configured service (default: Google, Cloudflare, ChatGPT, GitHub, Wikipedia, Bing, YouTube, Aparat, Digikala, Divar, Snapp) with green / yellow / orange / red status, latency in ms and a per-service mini chart
- NTP-synced clock (pool.ntp.org, time.google.com, time.cloudflare.com, time.windows.com)
- Public IP via api.ipify.org, with a copy button and a flash when it changes
- Desktop notifications when a service goes down or comes back
- Settings: ping interval (1–300 s), add/remove services, notifications on/off
- Ping history chart, pause, clear history, minimize to system tray
- Settings are stored in `internet_radar_config.json` next to the script

## Requirements

- Python 3.10+
- `pip install -r requirements.txt`
- Tkinter (bundled with Python on Windows; on Linux install `python3-tk`)
- On Linux/macOS the `ping` command must be available

## Run

```
python Internet_Radar.py
```

No installer, no accounts, no telemetry: the only network traffic is the pings you configure, NTP time sync and the public-IP lookup.

## License

Released under the [MIT License](LICENSE).
