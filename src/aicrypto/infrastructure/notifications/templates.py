"""消息模板读取与渲染（第二步：内容接入）。

- 模板正文存于 ``notification_templates``，按 (template_key, channel) 取最新版本（max(version)）。
- 占位符使用 ``string.Template`` 的 ``$name`` 语法；缺失变量抛 ``KeyError``，
  由调用方决定回退，而不是静默输出残缺文本。
- 没有模板时返回 ``None``，调用方使用代码内置渲染，保证未种子化时行为不变。
"""

from __future__ import annotations

from string import Template
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from aicrypto.infrastructure.database.models.notification import NotificationTemplate


def get_latest_body(db: Session, template_key: str, channel: str) -> str | None:
    """返回 (template_key, channel) 最新版本的正文；不存在则为 ``None``。"""
    return db.scalar(
        select(NotificationTemplate.body)
        .where(
            NotificationTemplate.template_key == template_key,
            NotificationTemplate.channel == channel,
        )
        .order_by(NotificationTemplate.version.desc())
        .limit(1)
    )


def render_body(body: str, variables: dict[str, Any]) -> str:
    """用 ``variables`` 替换正文中的 ``$name``。缺失变量抛 ``KeyError``。"""
    return Template(body).substitute({k: str(v) for k, v in variables.items()})


__all__ = ["get_latest_body", "render_body"]
