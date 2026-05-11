from __future__ import annotations
import threading
import tkinter as tk

import matplotlib
matplotlib.use("TkAgg")
matplotlib.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "sans-serif"]
matplotlib.rcParams["axes.unicode_minus"] = False
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

import customtkinter as ctk

from api_client import BalanceResult
from usage_tracker import (
    get_daily_usage, get_today_usage,
    get_usage_summary, get_per_model_stats, get_monthly_summary,
    get_usage_history, get_daily_usage_from_records,
)
from config import V4_PRICING


class DetailWindow(ctk.CTkToplevel):
    def __init__(self, tray_app, balance_result: BalanceResult | None):
        super().__init__()
        self.tray_app = tray_app
        self.title("DeepSeek V4 用量监控")
        self.geometry("900x640")
        self.minsize(780, 540)
        self.resizable(True, True)

        self._build_ui(balance_result)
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

    def _build_ui(self, balance_result: BalanceResult | None):
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        # ── Two-column layout ──
        outer = ctk.CTkFrame(self, fg_color="transparent")
        outer.pack(fill="both", expand=True, padx=14, pady=12)

        left_col = ctk.CTkFrame(outer, fg_color="transparent")
        left_col.pack(side="left", fill="both", expand=True, padx=(0, 8))

        right_col = ctk.CTkFrame(outer, fg_color="transparent")
        right_col.pack(side="right", fill="both", expand=True, padx=(8, 0))

        # ═══ LEFT COLUMN ═══
        self._build_balance_section(left_col, balance_result)
        self._build_model_section(left_col)
        self._build_chart_section(left_col)

        # ═══ RIGHT COLUMN ═══
        self._build_stats_section(right_col)
        self._build_daily_detail(right_col)

        # ── Bottom buttons ──
        btn_frame = ctk.CTkFrame(self, fg_color="transparent")
        btn_frame.pack(fill="x", padx=14, pady=(0, 8))
        ctk.CTkButton(btn_frame, text="设置", command=self._open_settings,
                      width=100, fg_color="#555555", hover_color="#666666").pack(side="left", padx=(0, 8))
        ctk.CTkButton(btn_frame, text="刷新", command=self._refresh, width=100).pack(side="left")

        self._pin_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(btn_frame, text="窗口固定", variable=self._pin_var,
                        command=self._toggle_pin, font=ctk.CTkFont(size=12)).pack(side="right", padx=(8, 0))

    # ── LEFT: Balance section ──────────────────────────────────

    def _build_balance_section(self, parent, balance_result):
        card = ctk.CTkFrame(parent, fg_color="#1E1E2E", corner_radius=10)
        card.pack(fill="x", pady=(0, 8))

        ctk.CTkLabel(card, text="账户概览",
                     font=ctk.CTkFont(size=15, weight="bold")).pack(anchor="w", padx=15, pady=(12, 8))

        if balance_result and balance_result.balance_infos:
            for info in balance_result.balance_infos:
                sym = "¥" if info.currency == "CNY" else "$"
                bal_frame = ctk.CTkFrame(card, fg_color="transparent")
                bal_frame.pack(fill="x", padx=15, pady=(0, 8))

                ctk.CTkLabel(bal_frame, text=f"{sym}{info.total_balance:.2f}",
                             font=ctk.CTkFont(size=30, weight="bold"),
                             text_color="#4CAF50").pack(side="left")

                detail = ctk.CTkFrame(bal_frame, fg_color="transparent")
                detail.pack(side="left", padx=20)
                ctk.CTkLabel(detail, text=f"赠金：{sym}{info.granted_balance:.2f}",
                             font=ctk.CTkFont(size=12), text_color="#AAAAAA").pack(anchor="w")
                ctk.CTkLabel(detail, text=f"充值：{sym}{info.topped_up_balance:.2f}",
                             font=ctk.CTkFont(size=12), text_color="#AAAAAA").pack(anchor="w")
        else:
            ctk.CTkLabel(card, text="请在设置中配置 API 密钥以查看余额",
                         font=ctk.CTkFont(size=13), text_color="#888888").pack(
                anchor="w", padx=15, pady=(0, 12))

        # Monthly cost
        monthly = get_monthly_summary()
        proxy = get_usage_summary()
        today = get_today_usage()

        if monthly.get("month_cost", 0) > 0 or proxy.get("today_cost", 0) > 0:
            cost_frame = ctk.CTkFrame(card, fg_color="transparent")
            cost_frame.pack(fill="x", padx=15, pady=(0, 12))
            if monthly.get("month_cost", 0) > 0:
                ctk.CTkLabel(cost_frame,
                             text=f"本月费用：${monthly['month_cost']:.4f}",
                             font=ctk.CTkFont(size=13), text_color="#FBBF24").pack(side="left", padx=(0, 20))
            if proxy.get("today_cost", 0) > 0:
                ctk.CTkLabel(cost_frame,
                             text=f"今日：${proxy['today_cost']:.4f}",
                             font=ctk.CTkFont(size=13), text_color="#89B4FA").pack(side="left")
        elif today:
            ctk.CTkLabel(card,
                         text=f"今日预估费用：{today.currency} {today.cost:.4f}",
                         font=ctk.CTkFont(size=13), text_color="#888888").pack(
                anchor="w", padx=15, pady=(0, 12))

    # ── LEFT: Per-model stats ──────────────────────────────────

    def _build_model_section(self, parent):
        card = ctk.CTkFrame(parent, fg_color="#1E1E2E", corner_radius=10)
        card.pack(fill="x", pady=(0, 8))

        ctk.CTkLabel(card, text="模型用量（代理记录，近30天）",
                     font=ctk.CTkFont(size=15, weight="bold")).pack(anchor="w", padx=15, pady=(12, 8))

        models = get_per_model_stats(30)
        if not models:
            ctk.CTkLabel(card, text="通过代理发送请求以查看模型统计。\n"
                         "将 base_url 设为 http://127.0.0.1:8000/v1",
                         font=ctk.CTkFont(size=12), text_color="#888888").pack(
                anchor="w", padx=15, pady=(0, 12))
            return

        for m in models[:4]:  # Show top 4 models
            self._add_model_row(card, m)

    def _add_model_row(self, parent, m: dict):
        model = m["model"]
        pricing = V4_PRICING.get(model, V4_PRICING["default"])

        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", padx=15, pady=3)

        # Model name + badge
        badge_color = "#818cf8" if "pro" in model.lower() else "#34d399"
        name_frame = ctk.CTkFrame(row, fg_color=badge_color, corner_radius=4)
        name_frame.pack(side="left")
        ctk.CTkLabel(name_frame, text=model, font=ctk.CTkFont(size=11, weight="bold"),
                     text_color="#000000").pack(padx=6, pady=1)

        # Stats
        stats = (
            f"Token：{m['total_tokens']:,}  |  "
            f"日均：{int(m['daily_avg_tokens']):,}  |  "
            f"费用：${m['total_cost']:.4f}  |  "
            f"请求：{m['requests']}  |  "
            f"单价：${pricing['input']}/{pricing['output']}/1M"
        )
        ctk.CTkLabel(row, text=stats, font=ctk.CTkFont(size=11),
                     text_color="#A0A0A0").pack(side="left", padx=8)

    # ── LEFT: 7-day chart ──────────────────────────────────────

    def _build_chart_section(self, parent):
        card = ctk.CTkFrame(parent, fg_color="#1E1E2E", corner_radius=10)
        card.pack(fill="both", expand=True)

        ctk.CTkLabel(card, text="近7日消耗趋势",
                     font=ctk.CTkFont(size=15, weight="bold")).pack(anchor="w", padx=15, pady=(12, 4))

        try:
            self._add_chart(card)
        except Exception:
            ctk.CTkLabel(card, text="图表加载失败",
                         font=ctk.CTkFont(size=13), text_color="#FF9800").pack(pady=20)

    def _add_chart(self, card):
        proxy_daily = get_daily_usage_from_records(days=7)
        if proxy_daily and any(d.get("cost", 0) > 0 for d in proxy_daily):
            dates = [d["date"][5:] for d in proxy_daily]
            costs = [d.get("cost", 0) for d in proxy_daily]
            title = "每日费用（代理记录）"
        else:
            bal_usage = get_daily_usage(days=7)
            if not bal_usage or not any(u.cost > 0 for u in bal_usage):
                chart_frame = tk.Frame(card, bg="#2B2B2B", height=180)
                chart_frame.pack(fill="both", expand=True, padx=10, pady=10)
                ctk.CTkLabel(chart_frame, text="暂无用量数据\n通过代理发送请求以记录用量",
                             font=ctk.CTkFont(size=13), text_color="#888888").pack(expand=True)
                return
            dates = [u.date[5:] for u in bal_usage]
            costs = [u.cost for u in bal_usage]
            title = "每日费用（余额估算）"

        chart_frame = tk.Frame(card, bg="#2B2B2B")
        chart_frame.pack(fill="both", expand=True, padx=10, pady=10)

        fig = Figure(figsize=(4.2, 2.4), dpi=100, facecolor="#2B2B2B")
        ax = fig.add_subplot(111)
        ax.set_facecolor("#2B2B2B")

        colors = ["#818cf8" if c > 0 else "#444466" for c in costs]
        bars = ax.bar(dates, costs, color=colors, alpha=0.9, width=0.55, edgecolor="#2B2B2B")
        for bar, cost in zip(bars, costs):
            if cost > 0:
                ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height(),
                        f"${cost:.3f}", ha="center", va="bottom", fontsize=7.5, color="#CCCCCC")
        ax.set_title(title, fontsize=9, color="#AAAAAA")
        ax.set_ylabel("费用 ($)", fontsize=8, color="#AAAAAA")
        ax.tick_params(colors="#AAAAAA", labelsize=7)
        ax.spines["bottom"].set_color("#555555")
        ax.spines["left"].set_color("#555555")
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        fig.tight_layout(pad=1.2)

        canvas = FigureCanvasTkAgg(fig, master=chart_frame)
        canvas.draw()
        canvas.get_tk_widget().pack(fill="both", expand=True)

    # ── RIGHT: Call stats ───────────────────────────────────────

    def _build_stats_section(self, parent):
        card = ctk.CTkFrame(parent, fg_color="#1E1E2E", corner_radius=10)
        card.pack(fill="x", pady=(0, 8))

        ctk.CTkLabel(card, text="API 调用统计",
                     font=ctk.CTkFont(size=15, weight="bold")).pack(anchor="w", padx=15, pady=(12, 8))

        summary = get_usage_summary()
        if summary and summary.get("total_requests", 0) > 0:
            # Two big numbers
            big_frame = ctk.CTkFrame(card, fg_color="transparent")
            big_frame.pack(fill="x", padx=15, pady=(0, 12))

            req_frame = ctk.CTkFrame(big_frame, fg_color="transparent")
            req_frame.pack(side="left", expand=True)
            ctk.CTkLabel(req_frame, text=f"{summary['total_requests']:,}",
                         font=ctk.CTkFont(size=32, weight="bold"),
                         text_color="#89B4FA").pack()
            ctk.CTkLabel(req_frame, text="累计请求次数",
                         font=ctk.CTkFont(size=12), text_color="#888888").pack()

            token_frame = ctk.CTkFrame(big_frame, fg_color="transparent")
            token_frame.pack(side="right", expand=True)
            ctk.CTkLabel(token_frame, text=f"{summary['total_tokens']:,}",
                         font=ctk.CTkFont(size=32, weight="bold"),
                         text_color="#A6E3A1").pack()
            ctk.CTkLabel(token_frame, text="累计 Token 消耗",
                         font=ctk.CTkFont(size=12), text_color="#888888").pack()

            # Sub stats
            sub_frame = ctk.CTkFrame(card, fg_color="transparent")
            sub_frame.pack(fill="x", padx=15, pady=(0, 12))
            ctk.CTkLabel(sub_frame,
                         text=f"累计费用：${summary['total_cost']:.4f}  |  "
                              f"今日请求：{summary['today_requests']} 次",
                         font=ctk.CTkFont(size=12), text_color="#AAAAAA").pack(anchor="w")
        else:
            ctk.CTkLabel(card, text="暂无 API 调用记录\n将 base_url 设为 http://127.0.0.1:8000/v1",
                         font=ctk.CTkFont(size=12), text_color="#888888").pack(
                anchor="w", padx=15, pady=(0, 15))

        # Recent requests
        ctk.CTkLabel(card, text="最近请求",
                     font=ctk.CTkFont(size=13, weight="bold")).pack(anchor="w", padx=15, pady=(0, 4))

        history = get_usage_history(limit=6)
        if history:
            for r in history:
                if r.get("status_code") != 200:
                    continue
                line = (f"{r['created_at'][:16]} | {r['model']} | "
                        f"提示:{r['prompt_tokens']:,} 补全:{r['completion_tokens']:,} "
                        f"总计:{r['total_tokens']:,}")
                ctk.CTkLabel(card, text=line, font=ctk.CTkFont(size=10),
                             text_color="#777777").pack(anchor="w", padx=15, pady=1)
            ctk.CTkLabel(card, text="").pack()  # spacer
        else:
            ctk.CTkLabel(card, text="--", font=ctk.CTkFont(size=11),
                         text_color="#555555").pack(anchor="w", padx=15, pady=(0, 8))

    # ── RIGHT: Daily consumption detail ─────────────────────────

    def _build_daily_detail(self, parent):
        card = ctk.CTkFrame(parent, fg_color="#1E1E2E", corner_radius=10)
        card.pack(fill="both", expand=True)

        ctk.CTkLabel(card, text="每日消耗明细（近7天）",
                     font=ctk.CTkFont(size=15, weight="bold")).pack(anchor="w", padx=15, pady=(12, 8))

        daily = get_daily_usage_from_records(days=7)

        if not daily:
            ctk.CTkLabel(card, text="暂无代理数据",
                         font=ctk.CTkFont(size=12), text_color="#888888").pack(
                anchor="w", padx=15, pady=10)
            return

        # Find max / min day
        max_day = max(daily, key=lambda d: d.get("tokens", 0))
        min_day = min((d for d in daily if d.get("tokens", 0) > 0), key=lambda d: d.get("tokens", 0), default=None)

        # Summary line
        total_week_tokens = sum(d.get("tokens", 0) for d in daily)
        ctk.CTkLabel(card,
                     text=f"本周合计：{total_week_tokens:,} Token  |  "
                          f"峰值：{max_day['date']} ({max_day['max_tokens']:,} Token)  |  "
                          f"最低：{min_day['date']} ({min_day['min_tokens']:,} Token)"
                          if min_day else f"本周合计：{total_week_tokens:,} Token",
                     font=ctk.CTkFont(size=11), text_color="#FBBF24").pack(anchor="w", padx=15, pady=(0, 8))

        # Per-day rows
        scroll_frame = ctk.CTkScrollableFrame(card, fg_color="transparent", height=160)
        scroll_frame.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        for d in daily:
            row = ctk.CTkFrame(scroll_frame, fg_color="#262637", corner_radius=4)
            row.pack(fill="x", pady=2)

            ctk.CTkLabel(row, text=d["date"], font=ctk.CTkFont(size=12, weight="bold"),
                         text_color="#CDD6F4").pack(side="left", padx=10, pady=4)

            tokens_str = f"{d['tokens']:,} Token"
            ctk.CTkLabel(row, text=tokens_str, font=ctk.CTkFont(size=12),
                         text_color="#A6E3A1").pack(side="left", padx=6)

            cost_str = f"${d['cost']:.4f}"
            ctk.CTkLabel(row, text=cost_str, font=ctk.CTkFont(size=12),
                         text_color="#FBBF24").pack(side="left", padx=6)

            req_str = f"{d['requests']} 次请求"
            ctk.CTkLabel(row, text=req_str, font=ctk.CTkFont(size=12),
                         text_color="#888888").pack(side="left", padx=6)

            # Bar indicator
            max_tokens = max(1, max_day.get("tokens", 1))
            bar_w = max(20, int((d.get("tokens", 0) / max_tokens) * 120))
            bar = ctk.CTkFrame(row, fg_color="#818cf8", corner_radius=2, width=bar_w, height=6)
            bar.pack(side="right", padx=10, pady=8)
            bar.pack_propagate(False)

    # ── Button actions ──────────────────────────────────────────

    def _open_settings(self):
        from ui.settings_window import SettingsWindow
        if self.tray_app._settings_window is not None:
            try:
                self.tray_app._settings_window.focus()
                return
            except Exception:
                self.tray_app._settings_window = None
        try:
            self.tray_app._settings_window = SettingsWindow(self.tray_app)
        except Exception:
            pass

    def _refresh(self):
        threading.Thread(target=self.tray_app.refresh_balance, daemon=True).start()
        self.after(2000, self._reload)

    def _reload(self):
        for widget in self.winfo_children():
            widget.destroy()
        self._build_ui(self.tray_app._balance_result)

    def _toggle_pin(self):
        pinned = self._pin_var.get()
        self.attributes("-topmost", pinned)

    def _on_close(self):
        self.tray_app._detail_window = None
        self.destroy()

    def focus(self):
        self._ensure_visible()
