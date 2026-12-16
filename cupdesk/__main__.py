"""从仓库根目录运行 python -m cupdesk。"""

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

from aio_pika.exceptions import AMQPException
from openai import OpenAIError

from .rabbitmq import ReviewInbox, deliver
from .workflow import run


def serve() -> None:
    import webbrowser
    from threading import Thread
    from time import sleep

    import uvicorn

    from .server import create_app

    parser = argparse.ArgumentParser(prog="cupdesk serve", description="启动运营工作台")
    parser.add_argument("--port", type=int, default=8790)
    parser.add_argument("--open", action="store_true", help="在浏览器中打开工作台")
    parser.add_argument("--model", help="用于文案校对的 OpenAI 模型")
    parser.add_argument("--router-model", help="使用 OpenAI 分类运营对话，默认在本地识别意图")
    parser.add_argument(
        "--embedding-model", default="", help="用于客服语义检索的 OpenAI 向量模型，默认关闭"
    )
    parser.add_argument("--rabbitmq", action="store_true", help="通过 RabbitMQ 处理审核通知")
    args = parser.parse_args(sys.argv[2:])
    if not 1 <= args.port <= 65535:
        parser.error("端口不在可用范围。")
    broker = os.getenv("CUPDESK_AMQP_URL") if args.rabbitmq else None
    if args.rabbitmq and not broker:
        parser.error("请设置 CUPDESK_AMQP_URL。")
    try:
        app = create_app(
            port=args.port,
            model=args.model,
            router_model=args.router_model,
            amqp_url=broker,
            embedding_model=args.embedding_model,
        )
    except ValueError as exc:
        parser.error(str(exc))
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=args.port))

    def open_browser():
        for _ in range(100):
            if server.started:
                webbrowser.open(f"http://127.0.0.1:{args.port}/")
                return
            sleep(0.1)

    if args.open:
        Thread(target=open_browser, daemon=True).start()
    server.run()


def main() -> None:
    if sys.argv[1:2] == ["serve"]:
        serve()
        return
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
