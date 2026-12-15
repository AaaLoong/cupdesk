"""RabbitMQ 通知通道。临时队列与收件箱的生命周期限于本次连接与进程。"""

import json

import aio_pika


class ReviewInbox:
    def __init__(self):
        self.records: dict[str, dict] = {}

    def accept(self, event: dict) -> None:
        key = event["event_id"]
        if key in self.records and self.records[key] != event:
            raise ValueError("同一事件编号对应两份不同的载荷。")
        self.records[key] = event


async def deliver(event: dict, url: str, inbox: ReviewInbox) -> None:
    if not event or event["event_type"] != "ad_plan.review_requested" or event["version"] != 1:
        raise ValueError("仅支持 v1 待审通知。")
    async with await aio_pika.connect(url, timeout=5) as connection:
        channel = await connection.channel(publisher_confirms=True, on_return_raises=True)
        queue = await channel.declare_queue(exclusive=True, timeout=5)
        message = aio_pika.Message(
            json.dumps(event).encode("utf-8"),
            message_id=event["event_id"],
            content_type="application/json",
        )
        # 发布确认与消费确认分开处理。失败时不向调用方返回成功。
        await channel.default_exchange.publish(
            message,
            routing_key=queue.name,
            mandatory=True,
            timeout=10,
        )
        received = await queue.get(no_ack=False, timeout=5)
        if received is None:
            raise RuntimeError("队列没有返回待审消息。")
        # 正常退出才 ACK。样本异常则拒收，不在临时队列里无限重试。
        async with received.process(requeue=False):
            payload = json.loads(received.body)
            if payload != event or received.message_id != payload["event_id"]:
                raise ValueError("收到的消息与待审事件不一致。")
            inbox.accept(payload)
