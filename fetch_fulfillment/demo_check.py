"""Exercise the complete ACP request and both worker exchanges in a local Bureau."""

import asyncio
from datetime import datetime, timezone
import importlib
import json
from pathlib import Path
import sys
import tempfile
from uuid import uuid4

from uagents import Agent, Context, Protocol
from uagents_core.contrib.protocols.chat import (
    ChatAcknowledgement, ChatMessage, TextContent, chat_protocol_spec,
)

from build_agents import ROLES, build

PROMPTS = [
    ("Review RX-102", "4/7 available", "2026-12-17"),
    ("Review RX-101", "3/3 available", "Prepare the complete order"),
    ("Review RX-103", "0/2 available", "2026-12-18"),
    ("Review RX-104", "pending confirmed replenishment", "Staff task draft"),
    ("Review KIT-201", "1/2 available", "2026-12-16"),
    ("Campus equipment stock report", "Portable projector", "Suggested additional order"),
    ("GEAR-A=1, GEAR-B=2", "GEAR-A): 1/1", "GEAR-B): 0/2"),
]


async def main():
    with tempfile.TemporaryDirectory() as folder:
        sys.path.insert(0, folder)
        addresses = {role: Agent(seed="public-demo-only-bms-" + role).address for role in ROLES}
        build(Path(folder), addresses, local=True)
        print("Generated standalone agents for ACP test", flush=True)
        modules = {role: importlib.import_module(role) for role in ROLES}
        desk = modules["desk"].agent
        demo = Agent(name="bms-qa", seed="public-demo-only-bms-qa")
        protocol = Protocol(spec=chat_protocol_spec)
        events = asyncio.Queue()

        @protocol.on_message(ChatAcknowledgement)
        async def on_ack(ctx: Context, sender: str, message: ChatAcknowledgement):
            if sender == desk.address:
                await events.put(message)

        @protocol.on_message(ChatMessage)
        async def on_reply(ctx: Context, sender: str, message: ChatMessage):
            if sender == desk.address:
                await events.put(message)

        demo.include(protocol)

        @demo.on_event("startup")
        async def check(ctx: Context):
            try:
                transcript = []
                for prompt, *expected in PROMPTS:
                    message = ChatMessage(timestamp=datetime.now(timezone.utc), msg_id=uuid4(),
                                          content=[TextContent(type="text", text=prompt)])
                    await ctx.send(desk.address, message)
                    ack = await asyncio.wait_for(events.get(), 20)
                    reply = await asyncio.wait_for(events.get(), 20)
                    assert ack.acknowledged_msg_id == message.msg_id
                    content = reply.text()
                    assert all(value in content for value in expected), content
                    assert "Agent route:" in content, content
                    transcript.append({"prompt": prompt, "result": content})
                    print("PASS", prompt, flush=True)
                Path(sys.argv[1]).write_text(json.dumps(transcript, indent=2), encoding="utf-8")
                done.set_result(None)
            except Exception as error:
                done.set_exception(error)

        done = asyncio.get_running_loop().create_future()
        for agent in [*[mod.agent for mod in modules.values()], demo]:
            # Skip registry calls for the local dispatch test.
            agent._registration_policy = None
            agent.setup()
        await asyncio.wait_for(done, 40)


if __name__ == "__main__":
    asyncio.run(main())
