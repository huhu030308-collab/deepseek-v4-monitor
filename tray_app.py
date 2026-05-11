from __future__ import annotations
import threading
import customtkinter as ctk
from PIL import Image, ImageDraw
import pystray
from pystray import MenuItem, Menu

from config import AppConfig, load_config, save_config
from api_client import DeepSeekClient, BalanceResult
from usage_tracker import init_db, record_snapshot


class TrayApp:
    def __init__(self, root: ctk.CTk, api_key_holder: dict):
        self.root = root
        self.api_key_holder = api_key_holder
        self.config = load_config()
        init_db()
        self.client: DeepSeekClient | None = None
        self._balance_result: BalanceResult | None = None
        self._refresh_timer: threading.Timer | None = None
        self._detail_window = None
        self._settings_window = None
        self.icon: pystray.Icon | None = None
        self._running = True

        if self.config.has_api_key:
            self.client = DeepSeekClient(self.config.api_key)
            api_key_holder["key"] = self.config.api_key

    # ── Icon ───────────────────────────────────────────────────

    def _create_icon(self, color: str = "gray") -> Image.Image:
        size = 64
        img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        cmap = {"green": "#4CAF50", "yellow": "#FF9800", "red": "#F44336", "gray": "#9E9E9E"}
        fill = cmap.get(color, "#9E9E9E")
        draw.rounded_rectangle([4, 4, 60, 60], radius=12, fill=fill)
        draw.text((18, 16), "DS", fill="white")
        return img

    def _status_color(self) -> str:
        if not self._balance_result or not self._balance_result.balance_infos:
            return "gray"
        total = sum(b.total_balance for b in self._balance_result.balance_infos)
        if total <= 0:
            return "red"
        if total < self.config.low_balance_threshold:
            return "yellow"
        return "green"

    def _update_icon(self) -> None:
        if self.icon:
            color = self._status_color()
            self.icon.icon = self._create_icon(color)
            if self._balance_result and self._balance_result.balance_infos:
                total = sum(b.total_balance for b in self._balance_result.balance_infos)
                curr = self._balance_result.balance_infos[0].currency
                self.icon.title = f"DeepSeek: {total:.2f} {curr}"
            else:
                self.icon.title = "DeepSeek 用量监控"

    # ── Balance refresh ────────────────────────────────────────

    def refresh_balance(self) -> None:
        if not self.client:
            return
        try:
            self._balance_result = self.client.get_balance()
            for info in self._balance_result.balance_infos:
                record_snapshot(info.currency, info.total_balance,
                                info.granted_balance, info.topped_up_balance)
            self._update_icon()
            self._check_low_balance()
        except Exception:
            if self.icon:
                self.icon.title = "DeepSeek: 查询失败"
        finally:
            self._schedule_refresh()

    def _check_low_balance(self) -> None:
        if not self._balance_result or not self._balance_result.balance_infos:
            return
        total = sum(b.total_balance for b in self._balance_result.balance_infos)
        if total < self.config.low_balance_threshold:
            if self.icon:
                self.icon.notify(
                    f"余额不足！当前余额: {total:.2f}",
                    "DeepSeek 用量监控",
                )

    def _schedule_refresh(self) -> None:
        if self._refresh_timer:
            self._refresh_timer.cancel()
        if not self._running:
            return
        self._refresh_timer = threading.Timer(
            self.config.refresh_interval_min * 60, self.refresh_balance
        )
        self._refresh_timer.daemon = True
        self._refresh_timer.start()

    # ── Tray menu callbacks ────────────────────────────────────

    def _on_click(self, icon, item) -> None:
        self.root.after(50, self._show_detail)

    def _on_refresh(self, icon, item) -> None:
        threading.Thread(target=self.refresh_balance, daemon=True).start()

    def _on_settings(self, icon, item) -> None:
        self.root.after(50, self._show_settings)

    def _on_quit(self, icon, item) -> None:
        self._running = False
        if self._refresh_timer:
            self._refresh_timer.cancel()
        self.root.after(50, self._quit)

    def _quit(self) -> None:
        self.root.quit()
        self.root.destroy()

    def _show_detail(self) -> None:
        from ui.detail_window import DetailWindow
        if self._detail_window is not None:
            try:
                self._detail_window.focus()
                return
            except Exception:
                self._detail_window = None
        try:
            self._detail_window = DetailWindow(self, self._balance_result)
        except Exception:
            pass

    def _show_settings(self) -> None:
        from ui.settings_window import SettingsWindow
        if self._settings_window is not None:
            try:
                self._settings_window.focus()
                return
            except Exception:
                self._settings_window = None
        try:
            self._settings_window = SettingsWindow(self)
        except Exception:
            pass

    def reload_client(self) -> None:
        self.config = load_config()
        self.api_key_holder["key"] = self.config.api_key
        if self.config.has_api_key:
            self.client = DeepSeekClient(self.config.api_key)
        else:
            self.client = None

    # ── Start ──────────────────────────────────────────────────

    def _run_tray(self) -> None:
        menu = Menu(
            MenuItem("详情", self._on_click, default=True),
            MenuItem("刷新余额", self._on_refresh),
            MenuItem("设置", self._on_settings),
            Menu.SEPARATOR,
            MenuItem("退出", self._on_quit),
        )
        self.icon = pystray.Icon("DeepSeek Monitor", self._create_icon("gray"),
                                 "DeepSeek 用量监控", menu)
        self.icon.run()

    def start(self) -> None:
        tray_thread = threading.Thread(target=self._run_tray, daemon=True)
        tray_thread.start()
        if self.client:
            threading.Thread(target=self.refresh_balance, daemon=True).start()
        # Auto-open detail window on first launch
        self.root.after(1000, self._show_detail)
        self.root.mainloop()
