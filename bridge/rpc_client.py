"""
Antigravity Connect-RPC Client Module.
Provides centralized helpers to detect language_server port/CSRF and dispatch messages.
"""

from bridge.antigravity_sync import (
    get_live_language_server_rpc,
    send_user_message_to_agent
)

__all__ = [
    "get_live_language_server_rpc",
    "send_user_message_to_agent"
]
