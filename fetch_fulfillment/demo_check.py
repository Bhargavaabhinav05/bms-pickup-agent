"""Exercise the complete ACP request and both worker exchanges in a local Bureau."""

import argparse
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
    ("Can I get medicine A and B?", "DEMO-A): 1/1", "DEMO-B): 0/1"),
    ("Can I get medicine A today? I need 8 of them", "DEMO-A): 8/8"),
    ("Can I get 2 units of medicine A and 7 units of medicine B?",
     "DEMO-A): 2/2", "DEMO-B): 0/7"),
]


async def main(transcript_path, interactive, question):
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

        async def ask(ctx, prompt):
            message = ChatMessage(timestamp=datetime.now(timezone.utc), msg_id=uuid4(),
                                  content=[TextContent(type="text", text=prompt)])
            await ctx.send(desk.address, message)
            ack = await asyncio.wait_for(events.get(), 20)
            reply = await asyncio.wait_for(events.get(), 20)
            assert ack.acknowledged_msg_id == message.msg_id
            return reply.text()

        async def show_reply(ctx, prompt):
            reply = await ask(ctx, prompt)
            display = reply.replace("\u2192", "->").replace("\xd7", "x")
            print(f"\n{display}\n")

        async def console(ctx):
            print("\nBMS Fulfillment Desk uses fictional inventory. Type quit to exit.")
            print("Try: Can I get medicine A and B?")
            print("Try: Can I get 2 units of medicine A and 7 units of medicine B?")
            print("Try: Review RX-104, or pharmacy stock report.\n")
            while True:
                try:
                    prompt = (await asyncio.to_thread(input, "You > ")).strip()
                except EOFError:
                    return
                if prompt.lower() in {"quit", "exit"}:
                    return
                if prompt:
                    await show_reply(ctx, prompt)

        @demo.on_event("startup")
        async def check(ctx: Context):
            try:
                if question:
                    await show_reply(ctx, question)
                if interactive:
                    await console(ctx)
                elif not question:
                    transcript = []
                    for prompt, *expected in PROMPTS:
                        content = await ask(ctx, prompt)
                        assert all(value in content for value in expected), content
                        assert "Agent route:" in content, content
                        transcript.append({"prompt": prompt, "result": content})
                        print("PASS", prompt, flush=True)
                    transcript_path.write_text(json.dumps(transcript, indent=2), encoding="utf-8")
                done.set_result(None)
            except Exception as error:
                done.set_exception(error)

        done = asyncio.get_running_loop().create_future()
        for agent in [*[mod.agent for mod in modules.values()], demo]:
            # Skip registry calls for the local dispatch test.
            agent._registration_policy = None
            agent.setup()
        if interactive:
            await done
        else:
            await asyncio.wait_for(done, 40)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("words", nargs="*", help="Transcript path in test mode, or a startup question in interactive mode")
    parser.add_argument("--interactive", action="store_true")
    parser.add_argument("--ask", help="Send one question and exit")
    args = parser.parse_intermixed_args()
    if args.ask is not None and not args.ask.strip():
        parser.error("--ask requires a question")
    question = args.ask
    transcript_path = Path("transcript.json")
    if args.interactive:
        if question and args.words:
            parser.error("Provide the startup question only once")
        question = question or " ".join(args.words)
    elif len(args.words) > 1 or (question and args.words):
        parser.error("Quote the complete question after --ask")
    elif args.words:
        transcript_path = Path(args.words[0])
    asyncio.run(main(transcript_path, args.interactive, question))
