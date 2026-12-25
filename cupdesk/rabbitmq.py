"""RabbitMQ 待审通知。生产向持久队列发布，示例使用临时队列往返。"""

import json
import os
import re

import aio_pika
from aiormq import spec


def review_queue() -> str | None:
    """显式配置错误时停止发布，防止意外退回示例队列。"""
    name = os.getenv("CUPDESK_REVIEW_QUEUE")
    if not name:
        return None
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,254}", name) or name.lower().startswith(
        "amq."
    ):
        raise ValueError("CUPDESK_REVIEW_QUEUE 队列名无效。")
    return name


class ReviewInbox:
    def __init__(self):
        self.records: dict[str, dict] = {}

    def accept(self, event: dict) -> None:
        key = event["event_id"]
        if key in self.records and self.records[key] != event:
            raise ValueError("同一事件编号对应两份不同的载荷。")
        self.records[key] = event


async def deliver(event: dict, url: str, inbox: ReviewInbox) -> None:
    if (
        not isinstance(event, dict)
        or event.get("event_type") != "ad_plan.review_requested"
        or event.get("version") != 1
        or not isinstance(event.get("event_id"), str)
        or not event["event_id"].strip()
    ):
        raise ValueError("仅支持 v1 待审通知。")
    name = review_queue()
    async with await aio_pika.connect(url, timeout=5) as connection:
        channel = await connection.channel(publisher_confirms=True, on_return_raises=True)
        if name:
            queue = await channel.declare_queue(
                name, durable=True, exclusive=False, auto_delete=False, timeout=5
            )
        else:
            queue = await channel.declare_queue(exclusive=True, timeout=5)
        message = aio_pika.Message(
            json.dumps(event).encode("utf-8"),
            message_id=event["event_id"],
            content_type="application/json",
            delivery_mode=(
                aio_pika.DeliveryMode.PERSISTENT if name else aio_pika.DeliveryMode.NOT_PERSISTENT
            ),
        )
        confirmation = await channel.default_exchange.publish(
            message,
            routing_key=queue.name,
            mandatory=True,
            timeout=10,
        )
        if not isinstance(confirmation, spec.Basic.Ack):
            raise RuntimeError("RabbitMQ 未确认待审通知。")  # noqa: TRY004 - 代理未确认，属于投递失败
        if name:
            # broker 确认后才允许审核。消费者独立 ACK，重投时按 message_id 去重。
            return
        received = await queue.get(no_ack=False, timeout=5)
        if received is None:
            raise RuntimeError("队列没有返回待审消息。")
        # 正常退出才 ACK。样本异常则拒收，不在临时队列里无限重试。
        async with received.process(requeue=False):
            payload = json.loads(received.body)
            if payload != event or received.message_id != payload["event_id"]:
                raise ValueError("收到的消息与待审事件不一致。")
            inbox.accept(payload)
