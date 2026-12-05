import tkinter as tk
from tkinter import ttk
import subprocess
import sys
import threading
import time
import ntplib
import requests
import re
import queue
from datetime import datetime
from collections import defaultdict
import json
import os

try:
    from plyer import notification as _plyer_notif  # type: ignore
    plyer_notification = _plyer_notif
    NOTIFICATION_AVAILABLE = True
except ImportError:
    plyer_notification = None
    NOTIFICATION_AVAILABLE = False

try:
    import pystray
    from PIL import Image, ImageDraw
    TRAY_AVAILABLE = True
except ImportError:
    TRAY_AVAILABLE = False

__version__ = "1.0.0"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(BASE_DIR, "internet_radar_config.json")
ICON_FILE = os.path.join(BASE_DIR, "icon.ico")
NTP_INTERVAL = 900
IP_INTERVAL = 300
DEFAULT_PING_INTERVAL = 60

DEFAULT_SERVICES = {
    'Google': '8.8.8.8',
    'Cloudflare': '1.1.1.1',
    'ChatGPT': 'chatgpt.com',
    'GitHub': 'github.com',
    'Wikipedia': 'wikipedia.org',
    'Bing': 'bing.com',
    'YouTube': 'youtube.com',
    'Aparat': 'aparat.com',
    'Digikala': 'digikala.com',
    'Divar': 'divar.ir',
    'Snapp': 'snapp.ir'
}

COLORS = {
    'bg': '#1a1a2e',
    'card': '#16213e',
    'accent': '#0f3460',
    'text': '#e8e8e8',
    'text_dim': '#a0a0a0',
    'success': '#00d26a',
    'warning': '#f5a623',
    'slow': '#e67e22',
    'danger': '#e74c3c',
    'chart_bg': '#0d1b2a',
    'title_bar': '#0f0f1a'
}

NTP_SERVERS = ['pool.ntp.org', 'time.google.com', 'time.cloudflare.com', 'time.windows.com']

class ModernPingWidget:
    def __init__(self, root):
        self.root = root
        self.root.title("Internet Radar")
        if sys.platform == 'win32' and os.path.exists(ICON_FILE):
            try:
                self.root.iconbitmap(ICON_FILE)
            except Exception:
                pass
        self.root.configure(bg=COLORS['bg'])
        self.root.overrideredirect(True)
        self.root.attributes('-topmost', True)
        
        self.load_config()
        
        self.ping_history = defaultdict(list)
        self.service_widgets = {}
        self.running = True
        self.paused = False
        self.ntp_synced = False
        self.ntp_offset = 0
        self.current_ip = None
        self.last_ip = None
        self.update_queue = queue.Queue()
        self.previous_status = {}
        self.tray_icon = None
        
        self.create_ui()
        self.make_draggable()
        self.process_queue()
        
        threading.Thread(target=self.sync_ntp_time, daemon=True).start()
        threading.Thread(target=self.fetch_public_ip, daemon=True).start()
        self.update_clock()
        self._do_ping_cycle()

    def load_config(self):
        self.services = DEFAULT_SERVICES.copy()
        self.interval = DEFAULT_PING_INTERVAL
        self.notifications_enabled = True
        if not os.path.exists(CONFIG_FILE):
            return
        try:
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                cfg = json.load(f)
        except Exception:
            return
        if not isinstance(cfg, dict):
            return
        services = cfg.get("services")
        if isinstance(services, dict):
            self.services = {str(k).strip(): str(v).strip()
                             for k, v in services.items()
                             if str(k).strip() and str(v).strip()}
        interval = cfg.get("interval")
        if isinstance(interval, (int, float)) and not isinstance(interval, bool):
            self.interval = max(1, min(300, int(interval)))
        elif isinstance(interval, str) and interval.strip().isdigit():
            self.interval = max(1, min(300, int(interval.strip())))
        notifications = cfg.get("notifications")
        if isinstance(notifications, bool):
            self.notifications_enabled = notifications

    def save_config(self):
        cfg = {
            "services": self.services,
            "interval": self.interval,
            "notifications": self.notifications_enabled
        }
        try:
            with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
                json.dump(cfg, f, indent=2, ensure_ascii=False)
        except:
            pass

    def create_ui(self):
        self.main_frame = tk.Frame(self.root, bg=COLORS['bg'])
        self.main_frame.pack(fill='both', expand=True, padx=2, pady=2)
        
        title_bar = tk.Frame(self.main_frame, bg=COLORS['title_bar'], height=32)
        title_bar.pack(fill='x')
        title_bar.pack_propagate(False)
        
        title_label = tk.Label(title_bar, text="📡 Internet Radar", font=('Segoe UI', 10, 'bold'),
                              bg=COLORS['title_bar'], fg=COLORS['text'])
        title_label.pack(side='left', padx=8)
        
        btn_style = {
            'font': ('Segoe UI', 9), 'bg': COLORS['title_bar'],
            'fg': COLORS['text_dim'], 'bd': 0, 'padx': 4, 'pady': 0,
            'cursor': 'hand2'
        }

        # گروه ۱: بستن و مینیمایز
        close_btn = tk.Button(title_bar, text='✕', command=self.quit_app,
                            activebackground=COLORS['danger'], **btn_style)
        close_btn.pack(side='right', pady=0)

        if TRAY_AVAILABLE:
            tray_btn = tk.Button(title_bar, text='─', command=self.minimize_to_tray, **btn_style)
            tray_btn.pack(side='right', pady=0)

        # گروه ۲: تنظیمات
        settings_btn = tk.Button(title_bar, text='⚙', command=self.open_settings, **btn_style)
        settings_btn.pack(side='right', padx=(0, 8), pady=0)

        # جداکننده
        sep = tk.Frame(title_bar, width=1, height=14, bg=COLORS['text_dim'])
        sep.pack(side='right', padx=4, pady=6)

        # گروه ۳: ابزارها
        chart_btn = tk.Button(title_bar, text='📊', command=self.show_chart,
                            font=('Segoe UI', 7), bg=COLORS['title_bar'],
                            fg=COLORS['text_dim'], bd=0, padx=6, cursor='hand2',
                            height=1, width=2)
        chart_btn.pack(side='right')

        clear_btn = tk.Button(title_bar, text='⟳', command=self.clear_history, **btn_style)
        clear_btn.pack(side='right', pady=0)

        self.pause_btn = tk.Button(title_bar, text='⏸', command=self.toggle_pause, **btn_style)
        self.pause_btn.pack(side='right', pady=0)

        time_frame = tk.Frame(self.main_frame, bg=COLORS['bg'])
        time_frame.pack(fill='x', pady=(8, 4), padx=8)

        self.ntp_indicator = tk.Label(time_frame, text="◉ NTP", font=('Segoe UI', 8),
                                    bg=COLORS['bg'], fg=COLORS['text_dim'])
        self.ntp_indicator.pack(side='left')

        self.clock_label = tk.Label(time_frame, text="--:--:--", font=('Consolas', 12, 'bold'),
                                    bg=COLORS['bg'], fg=COLORS['text'])
        self.clock_label.pack(side='left', expand=True)

        self.interval_label = tk.Label(time_frame, text=f"⏱ {self.interval}s", font=('Segoe UI', 8),
                                    bg=COLORS['bg'], fg=COLORS['text_dim'])
        self.interval_label.pack(side='right')

        self.services_frame = tk.Frame(self.main_frame, bg=COLORS['bg'])
        self.services_frame.pack(fill='both', expand=True, padx=8, pady=4)
        
        self.rebuild_services_ui()
        
        footer = tk.Frame(self.main_frame, bg=COLORS['card'], height=28)
        footer.pack(fill='x', side='bottom')
        footer.pack_propagate(False)
        
        self.ip_label = tk.Label(footer, text="IP: Fetching...", font=('Consolas', 9),
                                 bg=COLORS['card'], fg=COLORS['text_dim'])
        self.ip_label.pack(side='left', padx=8)
        
        copy_btn = tk.Button(footer, text="📋", font=('Segoe UI', 8), bg=COLORS['card'],
                            fg=COLORS['text_dim'], bd=0, command=self.copy_ip, cursor='hand2')
        copy_btn.pack(side='right', padx=8)

    def rebuild_services_ui(self):
        for w in self.services_frame.winfo_children():
            w.destroy()
        self.service_widgets.clear()
        
        for name, host in self.services.items():
            self._create_service_card(name, host)
        
        self._resize_window()

    def _create_service_card(self, name, host):
        card = tk.Frame(self.services_frame, bg=COLORS['card'], height=36)
        card.pack(fill='x', pady=2)
        card.pack_propagate(False)
        
        name_label = tk.Label(card, text=name, font=('Segoe UI', 9),
                             bg=COLORS['card'], fg=COLORS['text'], anchor='w', width=22)
        name_label.pack(side='left', padx=(8, 4))
        
        status_dot = tk.Label(card, text="●", font=('Segoe UI', 10),
                             bg=COLORS['card'], fg=COLORS['text_dim'])
        status_dot.pack(side='left')
        
        ping_label = tk.Label(card, text="-- ms", font=('Consolas', 9),
                             bg=COLORS['card'], fg=COLORS['text_dim'], width=8)
        ping_label.pack(side='left', padx=4)
        
        chart_canvas = tk.Canvas(card, width=120, height=28, bg=COLORS['chart_bg'],
                                highlightthickness=0)
        chart_canvas.pack(side='right', padx=8)

        self.service_widgets[name] = {
            'card': card,
            'name_label': name_label,
            'status_dot': status_dot,
            'ping_label': ping_label,
            'chart': chart_canvas,
            'host': host
        }
        
        if name not in self.ping_history:
            self.ping_history[name] = []
        if name not in self.previous_status:
            self.previous_status[name] = None

    def _resize_window(self):
        base_height = 32 + 40 + 28 + 20
        service_height = len(self.services) * 40
        new_height = min(base_height + service_height, 700)
        self.root.geometry(f"420x{new_height}")

    def make_draggable(self):
        self.drag_data = {'x': 0, 'y': 0}
        self.main_frame.bind('<Button-1>', self._on_press)
        self.main_frame.bind('<B1-Motion>', self._on_drag)
        for child in self.main_frame.winfo_children():
            if not isinstance(child, tk.Button):
                child.bind('<Button-1>', self._on_press)
                child.bind('<B1-Motion>', self._on_drag)

    def _on_press(self, event):
        self.drag_data['x'] = event.x
        self.drag_data['y'] = event.y

    def _on_drag(self, event):
        x = self.root.winfo_x() + (event.x - self.drag_data['x'])
        y = self.root.winfo_y() + (event.y - self.drag_data['y'])
        self.root.geometry(f"+{x}+{y}")

    def process_queue(self):
        try:
            while True:
                task = self.update_queue.get_nowait()
                task()
        except queue.Empty:
            pass
        if self.running:
            self.root.after(50, self.process_queue)

    def sync_ntp_time(self):
        while self.running:
            synced = False
            for server in NTP_SERVERS:
                try:
                    client = ntplib.NTPClient()
                    response = client.request(server, version=3, timeout=2)
                    ntp_time = datetime.fromtimestamp(response.tx_time)
                    local_time = datetime.now()
                    self.ntp_offset = (ntp_time - local_time).total_seconds()
                    self.ntp_synced = True
                    self.ntp_server = server
                    ntp_delay_ms = (response.delay * 1000) if response.delay is not None else None
                    self.ntp_ping = ntp_delay_ms
                    ping_text = f" {ntp_delay_ms:3.0f}ms" if ntp_delay_ms is not None else ""
                    self.update_queue.put(lambda s=server, pt=ping_text: 
                        self.ntp_indicator.config(
                            fg=COLORS['success'], text=f"● {s}{pt}"))
                    synced = True
                    break
                except:
                    continue
            
            if not synced:
                self.ntp_synced = False
                self.ntp_server = None
                self.update_queue.put(lambda: 
                    self.ntp_indicator.config(
                        fg=COLORS['danger'], text="● Local"))
            
            time.sleep(NTP_INTERVAL)

    def get_current_time(self):
        if self.ntp_synced:
            return datetime.fromtimestamp(time.time() + self.ntp_offset)
        return datetime.now()

    def fetch_public_ip(self):
        while self.running:
            try:
                response = requests.get('https://api.ipify.org', timeout=5)
                new_ip = response.text.strip()
                if new_ip:
                    if self.current_ip and self.current_ip != new_ip:
                        self.last_ip = self.current_ip
                        self.update_queue.put(lambda: self.flash_ip_change())
                    self.current_ip = new_ip
                    self.update_queue.put(lambda ip=new_ip: self.ip_label.config(text=f"IP: {ip}"))
            except:
                self.update_queue.put(lambda: self.ip_label.config(text="IP: Error"))
            time.sleep(IP_INTERVAL)

    def flash_ip_change(self):
        self.ip_label.config(fg=COLORS['warning'])
        self.root.after(1000, lambda: self.ip_label.config(fg=COLORS['text_dim']))

    def update_clock(self):
        if self.running:
            current = self.get_current_time()
            self.clock_label.config(text=current.strftime("%Y.%m.%d, %H:%M:%S"))
            self.root.after(1000, self.update_clock)

    def ping_service(self, host):
        try:
            if sys.platform == 'win32':
                cmd = ['ping', '-n', '1', '-w', '2000', host]
                run_kwargs = {'creationflags': subprocess.CREATE_NO_WINDOW}
            elif sys.platform == 'darwin':
                cmd = ['ping', '-c', '1', '-t', '2', host]
                run_kwargs = {}
            else:  # Linux and other POSIX: -c count, -W timeout (seconds)
                cmd = ['ping', '-c', '1', '-W', '2', host]
                run_kwargs = {}
            result = subprocess.run(cmd, capture_output=True, text=True, **run_kwargs)
            if result.returncode == 0:
                match = re.search(r'time[=<](\d+(?:\.\d+)?)', result.stdout)
                if match:
                    return max(1, int(float(match.group(1))))
                return 1
            return None
        except Exception:
            return None

    def ping_all_services_parallel(self):
        results = {}
        threads = []
        lock = threading.Lock()
        
        def ping_worker(name, host):
            ping_time = self.ping_service(host)
            with lock:
                results[name] = ping_time
        
        for name, host in self.services.items():
            t = threading.Thread(target=ping_worker, args=(name, host))
            threads.append(t)
            t.start()
        
        for t in threads:
            t.join(timeout=3)
        
        return results

    def _do_ping_cycle(self):
        if not self.running:
            return
        if self.paused:
            self.root.after(500, self._do_ping_cycle)
            return
        
        def do_ping():
            results = self.ping_all_services_parallel()
            for name, ping_time in results.items():
                self.check_service_status_change(name, ping_time)
                self.update_queue.put(lambda n=name, p=ping_time: self.update_service_display(n, p))
        
        threading.Thread(target=do_ping, daemon=True).start()
        self.root.after(self.interval * 1000, self._do_ping_cycle)

    def check_service_status_change(self, name, ping_time):
        current_status = ping_time is not None
        prev = self.previous_status.get(name)
        
        if prev is not None and prev != current_status:
            if self.notifications_enabled:
                if current_status:
                    self.send_notification(f"{name} Online", f"{name} is now reachable")
                else:
                    self.send_notification(f"{name} Offline", f"{name} is not responding")
        
        self.previous_status[name] = current_status

    def send_notification(self, title: str, message: str) -> None:
        if not self.notifications_enabled or not NOTIFICATION_AVAILABLE:
            return
        if plyer_notification is None:
            return
        try:
            plyer_notification.notify(  # type: ignore[union-attr]
                title=title,
                message=message,
                app_name="Internet Radar",
                timeout=5
            )
        except Exception:
            pass

    def get_color_for_ping(self, ping_time):
        if ping_time is None:
            return COLORS['danger']
        if ping_time < 50:
            return COLORS['success']
        if ping_time < 150:
            return COLORS['warning']
        if ping_time < 1000:
            return COLORS['slow']
        return COLORS['danger']

    def update_service_display(self, name, ping_time):
        if name not in self.service_widgets:
            return
        
        widgets = self.service_widgets[name]
        color = self.get_color_for_ping(ping_time)
        
        widgets['status_dot'].config(fg=color)
        
        if ping_time is not None:
            widgets['ping_label'].config(text=f"{ping_time} ms", fg=color)
            self.ping_history[name].append(ping_time)
        else:
            widgets['ping_label'].config(text="Offline", fg=COLORS['danger'])
            self.ping_history[name].append(None)  # None به جای 0
        
        if len(self.ping_history[name]) > 30:
            self.ping_history[name] = self.ping_history[name][-30:]
        
        self.update_mini_chart(name)

    def update_mini_chart(self, name):
        if name not in self.service_widgets:
            return
        
        canvas = self.service_widgets[name]['chart']
        canvas.delete('all')
        
        history = self.ping_history[name]
        if not history:
            return
        
        width, height = 120, 28
        display_history = history[-30:]
        bar_width = width / 30
        
        valid_pings = [p for p in display_history if p and p > 0]
        max_ping = max(max(valid_pings) if valid_pings else 200, 100)
        
        for i, ping in enumerate(display_history):
            x1 = i * bar_width
            
            if ping and ping > 0:
                bar_height = min((ping / max_ping) * height, height)
                color = self.get_color_for_ping(ping)
                
                # رسم میله با گوشه‌های گرد بالا (شبیه‌سازی با خط ضخیم)
                canvas.create_rectangle(
                    x1 + 0.5, height - bar_height,
                    x1 + bar_width - 1, height,
                    fill=color, outline='', width=0
                )
            else:
                # آفلاین — میله قرمز خط‌دار تمام‌قد
                canvas.create_rectangle(
                    x1 + 0.5, 0,
                    x1 + bar_width - 1, height,
                    fill=COLORS['danger'], outline='', stipple='gray50'
                )

    def toggle_pause(self):
        self.paused = not self.paused
        if self.paused:
            self.pause_btn.config(text='▶')
        else:
            self.pause_btn.config(text='⏸')

    def clear_history(self):
        for name in self.ping_history:
            self.ping_history[name] = []
        for name in self.service_widgets:
            self.service_widgets[name]['chart'].delete('all')

    def copy_ip(self):
        if self.current_ip:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.current_ip)

    def show_chart(self):
        self.root.attributes('-topmost', False)

        chart_win = tk.Toplevel(self.root)
        chart_win.title("Ping History")
        chart_win.geometry("500x400")
        chart_win.configure(bg=COLORS['bg'])
        chart_win.resizable(False, False)
        chart_win.overrideredirect(True)
        chart_win.attributes('-topmost', True)

        chart_win.lift()
        chart_win.focus_force()
        chart_win.after(100, lambda: chart_win.lift())

        # ── حاشیه accent + فریم داخلی ──
        outer = tk.Frame(chart_win, bg=COLORS['accent'], bd=0)
        outer.pack(fill='both', expand=True, padx=1, pady=1)

        inner = tk.Frame(outer, bg=COLORS['bg'])
        inner.pack(fill='both', expand=True, padx=1, pady=1)

        # ── Title Bar ──
        title_bar = tk.Frame(inner, bg=COLORS['title_bar'], height=36)
        title_bar.pack(fill='x')
        title_bar.pack_propagate(False)

        tk.Label(title_bar, text="📊  Ping History", font=('Segoe UI', 11, 'bold'),
                bg=COLORS['title_bar'], fg=COLORS['text']).pack(side='left', padx=12)

        def close_chart():
            self.root.attributes('-topmost', True)
            self.root.lift()
            chart_win.destroy()

        tk.Button(title_bar, text='✕', font=('Segoe UI', 10), bg=COLORS['title_bar'],
                fg=COLORS['text_dim'], bd=0, padx=8, cursor='hand2',
                activebackground=COLORS['danger'], activeforeground='white',
                command=close_chart).pack(side='right', padx=(0, 4))

        # ── Drag ──
        drag_data = {'x': 0, 'y': 0}

        def on_press(e):
            drag_data['x'] = e.x
            drag_data['y'] = e.y

        def on_drag(e):
            x = chart_win.winfo_x() + (e.x - drag_data['x'])
            y = chart_win.winfo_y() + (e.y - drag_data['y'])
            chart_win.geometry(f"+{x}+{y}")

        title_bar.bind('<Button-1>', on_press)
        title_bar.bind('<B1-Motion>', on_drag)

        # ── بدنه اصلی ──
        body = tk.Frame(inner, bg=COLORS['bg'])
        body.pack(fill='both', expand=True, padx=16, pady=(12, 16))

        # ── کارت نمودار ──
        chart_card = tk.Frame(body, bg=COLORS['card'], bd=0)
        chart_card.pack(fill='both', expand=True)

        chart_card_inner = tk.Frame(chart_card, bg=COLORS['card'])
        chart_card_inner.pack(fill='both', expand=True, padx=14, pady=12)

        tk.Label(chart_card_inner, text="Live Chart", font=('Segoe UI', 10, 'bold'),
                bg=COLORS['card'], fg=COLORS['accent']).pack(anchor='w')

        tk.Frame(chart_card_inner, bg=COLORS['accent'], height=1).pack(fill='x', pady=(4, 10))

        canvas = tk.Canvas(chart_card_inner, bg=COLORS['chart_bg'], highlightthickness=0)
        canvas.pack(fill='both', expand=True)

        chart_win.update()
        width = canvas.winfo_width()
        height = canvas.winfo_height()

        all_pings = []
        for history in self.ping_history.values():
            all_pings.extend([p for p in history if p is not None and p > 0])

        if not all_pings:
            canvas.create_text(width // 2, height // 2, text="No data yet",
                            fill=COLORS['text_dim'], font=('Segoe UI', 12))
            return

        max_ping = max(all_pings)
        colors_list = [COLORS['success'], COLORS['warning'], COLORS['danger'],
                    '#3498db', '#9b59b6', '#1abc9c', '#e67e22']

        legend_y = 20
        for idx, (name, history) in enumerate(self.ping_history.items()):
            if not history:
                continue

            color = colors_list[idx % len(colors_list)]

            canvas.create_text(10, legend_y, text=f"● {name}", anchor='w',
                            fill=color, font=('Segoe UI', 8))
            legend_y += 15

            points = []
            valid_history = [p for p in history[-50:] if p is not None and p > 0]
            for i, ping in enumerate(valid_history):
                x = 10 + (i / max(len(valid_history) - 1, 1)) * (width - 20)
                y = height - 30 - (ping / max_ping) * (height - 60)
                points.append((x, y))

            if len(points) >= 2:
                for i in range(len(points) - 1):
                    canvas.create_line(points[i][0], points[i][1],
                                    points[i + 1][0], points[i + 1][1],
                                    fill=color, width=2)

        chart_win.protocol("WM_DELETE_WINDOW", close_chart)

    def open_settings(self):
        self.root.attributes('-topmost', False)

        settings_win = tk.Toplevel(self.root)
        settings_win.title("Settings")
        settings_win.geometry("400x600")
        settings_win.configure(bg=COLORS['bg'])
        settings_win.resizable(False, False)
        settings_win.overrideredirect(True)
        settings_win.attributes('-topmost', True)

        settings_win.lift()
        settings_win.focus_force()
        settings_win.after(100, lambda: settings_win.lift())

        outer = tk.Frame(settings_win, bg=COLORS['accent'], bd=0)
        outer.pack(fill='both', expand=True, padx=1, pady=1)

        inner = tk.Frame(outer, bg=COLORS['bg'])
        inner.pack(fill='both', expand=True, padx=1, pady=1)

        title_bar = tk.Frame(inner, bg=COLORS['title_bar'], height=36)
        title_bar.pack(fill='x')
        title_bar.pack_propagate(False)

        tk.Label(title_bar, text="⚙  Settings", font=('Segoe UI', 11, 'bold'),
                 bg=COLORS['title_bar'], fg=COLORS['text']).pack(side='left', padx=12)

        def close_settings():
            canvas.unbind_all("<MouseWheel>")
            self.root.attributes('-topmost', True)
            self.root.lift()
            settings_win.destroy()

        tk.Button(title_bar, text='✕', font=('Segoe UI', 10), bg=COLORS['title_bar'],
                  fg=COLORS['text_dim'], bd=0, padx=8, cursor='hand2',
                  activebackground=COLORS['danger'], activeforeground='white',
                  command=close_settings).pack(side='right', padx=(0, 4))

        drag_data = {'x': 0, 'y': 0}
        def on_press(e):
            drag_data['x'] = e.x
            drag_data['y'] = e.y
        def on_drag(e):
            x = settings_win.winfo_x() + (e.x - drag_data['x'])
            y = settings_win.winfo_y() + (e.y - drag_data['y'])
            settings_win.geometry(f"+{x}+{y}")
        title_bar.bind('<Button-1>', on_press)
        title_bar.bind('<B1-Motion>', on_drag)

        body = tk.Frame(inner, bg=COLORS['bg'])
        body.pack(fill='both', expand=True, padx=16, pady=(12, 16))

        section_general = tk.Frame(body, bg=COLORS['card'], bd=0)
        section_general.pack(fill='x', pady=(0, 12))

        section_general_inner = tk.Frame(section_general, bg=COLORS['card'])
        section_general_inner.pack(fill='x', padx=14, pady=12)

        tk.Label(section_general_inner, text="General", font=('Segoe UI', 10, 'bold'),
                 bg=COLORS['card'], fg=COLORS['accent']).pack(anchor='w')

        tk.Frame(section_general_inner, bg=COLORS['accent'], height=1).pack(fill='x', pady=(4, 10))

        interval_row = tk.Frame(section_general_inner, bg=COLORS['card'])
        interval_row.pack(fill='x', pady=(0, 8))

        tk.Label(interval_row, text="⏱  Ping Interval", font=('Segoe UI', 10),
                 bg=COLORS['card'], fg=COLORS['text']).pack(side='left')

        interval_right = tk.Frame(interval_row, bg=COLORS['card'])
        interval_right.pack(side='right')

        interval_var = tk.StringVar(value=str(self.interval))

        def adjust_interval(delta):
            try:
                val = int(interval_var.get()) + delta
                if val < 1:
                    val = 1
                if val > 300:
                    val = 300
                interval_var.set(str(val))
            except:
                pass

        minus_btn = tk.Button(interval_right, text="−", font=('Segoe UI', 10, 'bold'),
                              bg=COLORS['accent'], fg=COLORS['text'], bd=0, width=3,
                              cursor='hand2', command=lambda: adjust_interval(-1))
        minus_btn.pack(side='left')

        interval_entry = tk.Entry(interval_right, textvariable=interval_var, width=4,
                                  bg=COLORS['bg'], fg=COLORS['text'], insertbackground=COLORS['text'],
                                  font=('Consolas', 11), justify='center', bd=0)
        interval_entry.pack(side='left', padx=4)

        tk.Label(interval_right, text="sec", font=('Segoe UI', 9),
                 bg=COLORS['card'], fg=COLORS['text_dim']).pack(side='left', padx=(0, 4))

        plus_btn = tk.Button(interval_right, text="+", font=('Segoe UI', 10, 'bold'),
                             bg=COLORS['accent'], fg=COLORS['text'], bd=0, width=3,
                             cursor='hand2', command=lambda: adjust_interval(1))
        plus_btn.pack(side='left')

        notif_row = tk.Frame(section_general_inner, bg=COLORS['card'])
        notif_row.pack(fill='x')

        tk.Label(notif_row, text="🔔  Notifications", font=('Segoe UI', 10),
                 bg=COLORS['card'], fg=COLORS['text']).pack(side='left')

        notif_var = tk.BooleanVar(value=self.notifications_enabled)

        toggle_frame = tk.Frame(notif_row, bg=COLORS['card'])
        toggle_frame.pack(side='right')

        toggle_canvas = tk.Canvas(toggle_frame, width=44, height=24,
                                  bg=COLORS['card'], highlightthickness=0, cursor='hand2')
        toggle_canvas.pack()

        def draw_toggle():
            toggle_canvas.delete('all')
            if notif_var.get():
                toggle_canvas.create_rectangle(2, 2, 42, 22, fill=COLORS['success'],
                                               outline='', width=0)
                toggle_canvas.create_oval(22, 2, 42, 22, fill='white', outline='')
            else:
                toggle_canvas.create_rectangle(2, 2, 42, 22, fill=COLORS['text_dim'],
                                               outline='', width=0)
                toggle_canvas.create_oval(2, 2, 22, 22, fill='white', outline='')

        def toggle_notif(e=None):
            notif_var.set(not notif_var.get())
            draw_toggle()

        toggle_canvas.bind('<Button-1>', toggle_notif)
        draw_toggle()

        section_services = tk.Frame(body, bg=COLORS['card'], bd=0)
        section_services.pack(fill='both', expand=True, pady=(0, 12))

        section_services_inner = tk.Frame(section_services, bg=COLORS['card'])
        section_services_inner.pack(fill='both', expand=True, padx=14, pady=12)

        services_header = tk.Frame(section_services_inner, bg=COLORS['card'])
        services_header.pack(fill='x')

        tk.Label(services_header, text="Services", font=('Segoe UI', 10, 'bold'),
                 bg=COLORS['card'], fg=COLORS['accent']).pack(side='left')

        service_count_label = tk.Label(services_header, text=f"{len(self.services)} items",
                                       font=('Segoe UI', 8), bg=COLORS['card'], fg=COLORS['text_dim'])
        service_count_label.pack(side='right')

        tk.Frame(section_services_inner, bg=COLORS['accent'], height=1).pack(fill='x', pady=(4, 8))

        header_row = tk.Frame(section_services_inner, bg=COLORS['card'])
        header_row.pack(pady=(0, 4), anchor='center')

        tk.Label(header_row, text="Name", font=('Segoe UI', 8),
                bg=COLORS['card'], fg=COLORS['text_dim'], anchor='e').pack(side='left', padx=(0, 75))
        tk.Label(header_row, text="Host / IP", font=('Segoe UI', 8),
                bg=COLORS['card'], fg=COLORS['text_dim'], anchor='w').pack(side='right', padx=(0, 70))

        list_container = tk.Frame(section_services_inner, bg=COLORS['card'])
        list_container.pack(fill='both', expand=True)

        canvas = tk.Canvas(list_container, bg=COLORS['card'], highlightthickness=0)
        scrollbar = ttk.Scrollbar(list_container, orient='vertical', command=canvas.yview)
        scrollable = tk.Frame(canvas, bg=COLORS['card'])

        scrollable.bind('<Configure>', lambda e: canvas.configure(scrollregion=canvas.bbox('all')))
        canvas_window = canvas.create_window((0, 0), window=scrollable, anchor='n')
        def _on_canvas_configure(e):
            canvas.itemconfig(canvas_window, width=e.width)
        canvas.bind('<Configure>', _on_canvas_configure)
        canvas.configure(yscrollcommand=scrollbar.set)

        canvas.pack(side='left', fill='both', expand=True)
        scrollbar.pack(side='right', fill='y')

        def _on_mousewheel(event):
            canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
        canvas.bind_all("<MouseWheel>", _on_mousewheel)

        service_entries = []

        def update_count():
            service_count_label.config(text=f"{len(service_entries)} items")

        def add_service_row(name="", host=""):
            row = tk.Frame(scrollable, bg=COLORS['bg'], bd=0)
            row.pack(fill='x', pady=2)

            row_inner = tk.Frame(row, bg=COLORS['bg'])
            row_inner.pack(pady=4, anchor='center')

            name_entry = tk.Entry(row_inner, width=14, bg=COLORS['card'], fg=COLORS['text'],
                                insertbackground=COLORS['text'], font=('Segoe UI', 9),
                                bd=0, relief='flat', justify='center')

            name_entry.insert(0, name)
            name_entry.pack(side='left', padx=(0, 6))

            host_entry = tk.Entry(row_inner, width=18, bg=COLORS['card'], fg=COLORS['text'],
                                insertbackground=COLORS['text'], font=('Consolas', 9),
                                bd=0, relief='flat', justify='center')

            host_entry.insert(0, host)
            host_entry.pack(side='left', padx=(0, 6))

            def remove_row():
                row.destroy()
                service_entries.remove((name_entry, host_entry))
                update_count()

            remove_btn = tk.Button(row_inner, text="🗑", font=('Segoe UI', 9),
                                bg=COLORS['bg'], fg=COLORS['text_dim'], bd=0,
                                cursor='hand2', activebackground=COLORS['danger'],
                                activeforeground='white', command=remove_row,
                                width=3, height=1)
            remove_btn.pack(side='right', padx=(20, 0))


            service_entries.append((name_entry, host_entry))
            update_count()

        for name, host in self.services.items():
            add_service_row(name, host)

        bottom_bar = tk.Frame(body, bg=COLORS['bg'])
        bottom_bar.pack(fill='x')

        add_btn = tk.Button(bottom_bar, text="＋ Add Service", font=('Segoe UI', 9),
                            bg=COLORS['accent'], fg=COLORS['text'], bd=0,
                            padx=14, pady=6, cursor='hand2',
                            activebackground=COLORS['card'],
                            command=lambda: add_service_row())
        add_btn.pack(side='left')

        def save_settings():
            try:
                new_interval = int(interval_var.get())
                if new_interval < 1:
                    new_interval = 1
                if new_interval > 300:
                    new_interval = 300
            except Exception:
                new_interval = DEFAULT_PING_INTERVAL

            self.interval = new_interval
            self.notifications_enabled = notif_var.get()
            self.interval_label.config(text=f"⏱ {self.interval}s")

            new_services = {}
            for name_entry, host_entry in service_entries:
                name = name_entry.get().strip()
                host = host_entry.get().strip()
                if name and host:
                    new_services[name] = host

            self.services = new_services
            self.rebuild_services_ui()

            self.save_config()
            canvas.unbind_all("<MouseWheel>")
            self.root.attributes('-topmost', True)
            self.root.lift()
            settings_win.destroy()

        save_btn = tk.Button(bottom_bar, text="✓  Save", font=('Segoe UI', 9, 'bold'),
                             bg=COLORS['success'], fg='white', bd=0,
                             padx=20, pady=6, cursor='hand2',
                             activebackground='#00b359',
                             command=save_settings)
        save_btn.pack(side='right')

        def on_settings_close():
            canvas.unbind_all("<MouseWheel>")
            self.root.attributes('-topmost', True)
            self.root.lift()
            settings_win.destroy()

        settings_win.protocol("WM_DELETE_WINDOW", on_settings_close)

    def _create_tray_image(self):
        if os.path.exists(ICON_FILE):
            try:
                img = Image.open(ICON_FILE)
                img.thumbnail((64, 64))
                return img.convert('RGBA')
            except Exception:
                pass
        img = Image.new('RGB', (64, 64), COLORS['bg'])
        draw = ImageDraw.Draw(img)
        draw.ellipse([16, 16, 48, 48], fill=COLORS['success'])
        return img

    def minimize_to_tray(self):
        if not TRAY_AVAILABLE:
            return
        
        self.root.withdraw()
        
        menu = pystray.Menu(
            pystray.MenuItem("Show", self._tray_show),
            pystray.MenuItem("Quit", self._tray_quit)
        )
        
        self.tray_icon = pystray.Icon("InternetRadar", self._create_tray_image(),
                                      "Internet Radar", menu)
        threading.Thread(target=self.tray_icon.run, daemon=True).start()

    def _tray_show(self):
        if self.tray_icon:
            self.tray_icon.stop()
            self.tray_icon = None
        self.root.after(0, self._restore_window)

    def _restore_window(self):
        self.root.deiconify()
        self.root.lift()
        self.root.attributes('-topmost', True)

    def _tray_quit(self):
        if self.tray_icon:
            self.tray_icon.stop()
        self.root.after(0, self.quit_app)

    def quit_app(self):
        self.save_config()
        self.running = False
        if self.tray_icon:
            try:
                self.tray_icon.stop()
            except:
                pass
        self.root.destroy()

if __name__ == "__main__":
    root = tk.Tk()
    app = ModernPingWidget(root)
    root.mainloop()
