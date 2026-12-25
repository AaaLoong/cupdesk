"""检查生产审核通知发布契约，不连接真实 broker。"""

import json
import os
import unittest
from unittest.mock import AsyncMock, Mock, patch

import aio_pika
from aiormq import spec

from cupdesk.rabbitmq import ReviewInbox, deliver, review_queue


class BrokerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.name = "cupdesk.review-v1"
        self.enterContext(patch.dict(os.environ, CUPDESK_REVIEW_QUEUE=self.name))
        self.connect = self.enterContext(
            patch("cupdesk.rabbitmq.aio_pika.connect", new_callable=AsyncMock)
        )
        connection = self.connect.return_value.__aenter__.return_value
        self.channel = connection.channel
        self.declare = self.channel.return_value.declare_queue
        self.queue = self.declare.return_value
        self.queue.name = self.name
        self.publish = self.channel.return_value.default_exchange.publish
        self.publish.return_value = spec.Basic.Ack()
        self.inbox = ReviewInbox()
        self.event = {
            "version": 1,
            "event_id": "EVT-123",
            "event_type": "ad_plan.review_requested",
            "plan_id": "PLAN-123",
        }

    async def send(self):
        await deliver(self.event, "amqp://test.invalid/", self.inbox)

    async def test_persistent_mandatory_publish_without_local_consumer(self):
        await self.send()
        self.channel.assert_awaited_once_with(publisher_confirms=True, on_return_raises=True)
        self.declare.assert_awaited_once_with(
            self.name, durable=True, exclusive=False, auto_delete=False, timeout=5
        )
        message = self.publish.await_args.args[0]
        self.assertEqual(message.delivery_mode, aio_pika.DeliveryMode.PERSISTENT)
        self.assertEqual(message.message_id, self.event["event_id"])
        self.assertEqual(json.loads(message.body), self.event)
        self.publish.assert_awaited_once_with(
            message, routing_key=self.name, mandatory=True, timeout=10
        )
        self.queue.get.assert_not_called()
        self.assertFalse(self.inbox.records)

    async def test_missing_or_negative_confirmation_and_transport_errors(self):
        for frame in (None, False, spec.Basic.Nack(), spec.Basic.Reject()):
            with self.subTest(frame=frame), self.assertRaises(RuntimeError):
                self.publish.return_value = frame
                await self.send()
        self.publish.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            await self.send()
        self.publish.side_effect = None
        self.publish.return_value = spec.Basic.Ack()
        await self.send()
        self.assertEqual(
            {call.args[0].message_id for call in self.publish.await_args_list}, {"EVT-123"}
        )
        self.queue.get.assert_not_called()
        self.assertFalse(self.inbox.records)

    async def test_reject_invalid_queue_or_missing_dedupe_id(self):
        for name in [" ", "a/b", "amq.reserved", "foo\n", "a" * 256]:
            with (
                self.subTest(name=name),
                patch.dict(os.environ, CUPDESK_REVIEW_QUEUE=name),
                self.assertRaises(ValueError),
            ):
                await self.send()
        del self.event["event_id"]
        with self.assertRaises(ValueError):
            await self.send()
        self.connect.assert_not_called()

    async def test_temporary_demo_queue_still_consumes(self):
        os.environ.pop("CUPDESK_REVIEW_QUEUE")
        self.assertIsNone(review_queue())
        received = Mock()
        received.message_id = self.event["event_id"]
        received.body = json.dumps(self.event).encode("utf-8")
        received.process.return_value = AsyncMock()
        self.queue.get.return_value = received
        await self.send()
        self.declare.assert_awaited_once_with(exclusive=True, timeout=5)
        self.queue.get.assert_awaited_once_with(no_ack=False, timeout=5)
        received.process.assert_called_once_with(requeue=False)
        self.assertEqual(self.inbox.records, {self.event["event_id"]: self.event})
