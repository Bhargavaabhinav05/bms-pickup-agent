"""Fetch.ai Agent Chat Protocol and structured worker messages."""

from datetime import datetime, timezone
from uuid import uuid4
from uagents import Agent, Context, Model, Protocol
from uagents_core.contrib.protocols.chat import (
    ChatAcknowledgement, ChatMessage, EndSessionContent, TextContent, chat_protocol_spec,
)

ROLE = __ROLE__
CHECK_ADDRESS = __CHECK__
PLAN_ADDRESS = __PLAN__

agent = Agent(**LOCAL_OPTIONS)
chat = Protocol(spec=chat_protocol_spec)


class StockRequest(Model):
    prompt: str


class StockResult(Model):
    report: dict | None = None
    error: str | None = None


class PlanRequest(Model):
    report: dict


class PlanResult(Model):
    draft: str


@chat.on_message(ChatMessage)
async def on_chat(ctx: Context, sender: str, message: ChatMessage):
    await ctx.send(sender, ChatAcknowledgement(
        timestamp=datetime.now(timezone.utc), acknowledged_msg_id=message.msg_id,
    ))
    text = message.text()
    if not text:
        return
    try:
        reply = await respond(ctx, text)
    except ValueError as error:
        reply = str(error)
    await ctx.send(sender, ChatMessage(
        timestamp=datetime.now(timezone.utc), msg_id=uuid4(),
        content=[TextContent(type="text", text=reply), EndSessionContent(type="end-session")],
    ))


@chat.on_message(ChatAcknowledgement)
async def on_ack(ctx: Context, sender: str, message: ChatAcknowledgement):
    pass


async def respond(ctx, prompt):
    request = parse_request(prompt, CATALOGS)
    if ROLE == "inventory":
        return stock_text(inspect_stock(request, CATALOGS))
    if not CHECK_ADDRESS:
        return "The Inventory Check worker address needs to be configured by the host."
    stock, _ = await ctx.send_and_receive(CHECK_ADDRESS, StockRequest(prompt=prompt),
                                         StockResult, timeout=8)
    if stock is None:
        return "Inventory Check did not return a result. Please retry shortly."
    if stock.error or stock.report is None:
        return stock.error or "Inventory Check returned no stock report."
    if ROLE == "planner":
        return plan(stock.report)
    if not PLAN_ADDRESS:
        return stock_text(stock.report) + "\nThe Fulfillment Planner address needs to be configured by the host."
    result, _ = await ctx.send_and_receive(PLAN_ADDRESS, PlanRequest(report=stock.report),
                                          PlanResult, timeout=8)
    if result is None:
        return stock_text(stock.report) + "\nFulfillment Planner did not return a result. Please retry shortly."
    return stock_text(stock.report) + "\n\n" + result.draft + (
        "\n\nAgent route: Fulfillment Desk → Inventory Check → Fulfillment Planner."
    )


if ROLE == "inventory":
    @agent.on_message(StockRequest, replies={StockResult})
    async def check_inventory(ctx: Context, sender: str, message: StockRequest):
        try:
            request = parse_request(message.prompt, CATALOGS)
            result = StockResult(report=inspect_stock(request, CATALOGS))
        except ValueError as error:
            result = StockResult(error=str(error))
        await ctx.send(sender, result)


if ROLE == "planner":
    @agent.on_message(PlanRequest, replies={PlanResult})
    async def prepare_plan(ctx: Context, sender: str, message: PlanRequest):
        if sender != DESK_ADDRESS:
            await ctx.send(sender, PlanResult(draft="Use this agent's chat interface for a demo fulfillment plan."))
            return
        await ctx.send(sender, PlanResult(draft=plan(message.report)))


agent.include(chat, publish_manifest=not LOCAL_OPTIONS)
