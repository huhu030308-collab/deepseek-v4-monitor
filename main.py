"""DeepSeek V4 API Monitor — Entry point.

Starts the proxy server in a background thread, then launches the
customtkinter tray application.
"""
import customtkinter as ctk

from proxy_server import start_proxy
from tray_app import TrayApp


def main():
    # Shared mutable dict so settings changes propagate to the proxy server
    api_key_holder = {}

    # Start the FastAPI proxy server in a background daemon thread
    start_proxy(api_key_holder)
    print("DeepSeek V4 Monitor proxy: http://127.0.0.1:8000")

    # Launch the tray application (blocks on customtkinter mainloop)
    root = ctk.CTk()
    root.withdraw()

    app = TrayApp(root, api_key_holder)
    app.start()


if __name__ == "__main__":
    main()
