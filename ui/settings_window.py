import sys
import os
import threading
import winreg
import customtkinter as ctk

from config import AppConfig, save_config
from api_client import DeepSeekClient


class SettingsWindow(ctk.CTkToplevel):
    def __init__(self, tray_app):
        super().__init__()
        self.tray_app = tray_app
        self.title("DeepSeek V4 监控 - 设置")
        self.geometry("440x430")
        self.resizable(False, False)

        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(100, self._ensure_visible)

    def _ensure_visible(self):
        try:
            self.deiconify()
            self.lift()
            self.focus_force()
            self.attributes("-topmost", True)
            self.after(200, lambda: self.attributes("-topmost", False))
        except Exception:
            pass

    def _build_ui(self):
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        main = ctk.CTkFrame(self, fg_color="transparent")
        main.pack(fill="both", expand=True, padx=25, pady=20)

        ctk.CTkLabel(main, text="设置", font=ctk.CTkFont(size=22, weight="bold")).pack(pady=(0, 20))

        # API Key
        ctk.CTkLabel(main, text="API 密钥", font=ctk.CTkFont(size=14)).pack(anchor="w")
        self.api_key_entry = ctk.CTkEntry(main, show="*", width=390, height=38)
        self.api_key_entry.pack(pady=(4, 12))
        if self.tray_app.config.api_key:
            self.api_key_entry.insert(0, self.tray_app.config.api_key)

        # Show key toggle
        self.show_key_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(main, text="显示密钥", variable=self.show_key_var,
                        command=self._toggle_show_key, font=ctk.CTkFont(size=12)).pack(anchor="w", pady=(0, 8))

        # Refresh interval
        ctk.CTkLabel(main, text="刷新间隔（分钟）", font=ctk.CTkFont(size=14)).pack(anchor="w")
        self.refresh_entry = ctk.CTkEntry(main, width=390, height=38)
        self.refresh_entry.pack(pady=(4, 12))
        self.refresh_entry.insert(0, str(self.tray_app.config.refresh_interval_min))

        # Low balance threshold
        ctk.CTkLabel(main, text="低余额告警阈值（元）", font=ctk.CTkFont(size=14)).pack(anchor="w")
        self.threshold_entry = ctk.CTkEntry(main, width=390, height=38)
        self.threshold_entry.pack(pady=(4, 12))
        self.threshold_entry.insert(0, str(self.tray_app.config.low_balance_threshold))

        # Auto-start
        self.auto_start_var = ctk.BooleanVar(value=self.tray_app.config.auto_start)
        ctk.CTkCheckBox(main, text="开机自启动", variable=self.auto_start_var,
                        font=ctk.CTkFont(size=14)).pack(anchor="w", pady=(4, 20))

        # Buttons
        btn_frame = ctk.CTkFrame(main, fg_color="transparent")
        btn_frame.pack(fill="x")

        ctk.CTkButton(btn_frame, text="保存", command=self._save, width=160).pack(
            side="left", expand=True, padx=(0, 8))
        ctk.CTkButton(btn_frame, text="取消", command=self._on_close,
                      width=160, fg_color="#555555", hover_color="#666666").pack(
            side="right", expand=True, padx=(8, 0))

        self.status_label = ctk.CTkLabel(main, text="", font=ctk.CTkFont(size=12), text_color="#4CAF50")
        self.status_label.pack(pady=(10, 0))

    def _toggle_show_key(self):
        self.api_key_entry.configure(show="" if self.show_key_var.get() else "*")

    def _save(self):
        api_key = self.api_key_entry.get().strip()
        if not api_key:
            self.status_label.configure(text="请输入 API 密钥", text_color="#F44336")
            return

        try:
            refresh = int(self.refresh_entry.get().strip())
            if refresh < 1:
                raise ValueError
        except ValueError:
            self.status_label.configure(text="刷新间隔必须为正整数", text_color="#F44336")
            return

        try:
            threshold = float(self.threshold_entry.get().strip())
            if threshold < 0:
                raise ValueError
        except ValueError:
            self.status_label.configure(text="告警阈值必须为非负数", text_color="#F44336")
            return

        # Validate API key before saving
        self.status_label.configure(text="正在验证 API 密钥...", text_color="#FF9800")
        self.update()
        from api_client import validate_api_key
        is_valid, err_msg = validate_api_key(api_key)
        if not is_valid:
            self.status_label.configure(text=err_msg, text_color="#F44336")
            return

        config = self.tray_app.config
        config.api_key = api_key
        config.refresh_interval_min = refresh
        config.low_balance_threshold = threshold
        config.auto_start = self.auto_start_var.get()

        save_config(config)
        self.tray_app.reload_client()
        self._set_auto_start(config.auto_start)

        self.status_label.configure(text="保存成功", text_color="#4CAF50")
        threading.Thread(target=self.tray_app.refresh_balance, daemon=True).start()

    def _set_auto_start(self, enable: bool):
        if sys.platform != "win32":
            return
        key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        app_name = "DeepSeekMonitor"
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE)
            if enable:
                exe_path = os.path.abspath(sys.argv[0])
                if exe_path.endswith(".py"):
                    exe_path = f'"{sys.executable}" "{exe_path}"'
                else:
                    exe_path = f'"{exe_path}"'
                winreg.SetValueEx(key, app_name, 0, winreg.REG_SZ, exe_path)
            else:
                try:
                    winreg.DeleteValue(key, app_name)
                except FileNotFoundError:
                    pass
            winreg.CloseKey(key)
        except OSError:
            pass

    def _on_close(self):
        self.tray_app._settings_window = None
        self.destroy()

    def focus(self):
        self._ensure_visible()
