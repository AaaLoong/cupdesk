"""从仓库根目录运行 python -m cupdesk。"""

import argparse
import asyncio
import json
import os
from pathlib import Path

from aio_pika.exceptions import AMQPException
from openai import OpenAIError

from .rabbitmq import ReviewInbox, deliver
from .workflow import run


def main() -> None:
    parser = argparse.ArgumentParser(description="Cupdesk 单次运营工作流")
    parser.add_argument("--budget", type=int, help="覆盖日预算（整数欧元）")
    parser.add_argument("--model", help="启用 OpenAI 文案校对并指定支持结构化输出的模型")
    parser.add_argument(
        "--rabbitmq", action="store_true", help="通过临时 RabbitMQ 队列收发待审事件"
    )
    args = parser.parse_args()
    if args.model and not os.getenv("OPENAI_API_KEY"):
        parser.error("启用模型时需设置 OPENAI_API_KEY。")

    sample_path = Path(__file__).resolve().parents[1] / "examples" / "cup-450.json"
    sample = json.loads(sample_path.read_text(encoding="utf-8"))
    try:
        result = run(sample, budget=args.budget, model=args.model)
        if args.rabbitmq and "review" in result:
            url = os.getenv("CUPDESK_AMQP_URL")
            if not url:
                parser.error("启用消息收发时需设置 CUPDESK_AMQP_URL。")
            inbox = ReviewInbox()
            asyncio.run(deliver(result["review"], url, inbox))
            result["rabbitmq"] = {"acknowledged": list(inbox.records)}
    except (OpenAIError, AMQPException, ValueError, RuntimeError, OSError) as exc:
        parser.exit(1, f"工作流失败（{type(exc).__name__}），请核对样本和所选服务配置。\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
