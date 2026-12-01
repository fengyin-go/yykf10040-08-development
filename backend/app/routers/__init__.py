"""业务路由汇总：通用资源路由之外，退场交接有独立的动作路由。"""
from __future__ import annotations

from app.routers import exit_handover, resource

ROUTERS = [exit_handover, resource]
