"""Where messages come from and where replies go.

The real deployment reads iMessage on a Mac and replies through it. Here both
sides are plain JSONL files so the whole loop runs anywhere. Swap in your own
classes with the same two methods.
"""
import json
import os
from dataclasses import dataclass
from typing import Iterator, Optional


@dataclass
class Message:
    id: str        # stable, increasing id from the source (e.g. a chat.db ROWID)
    thread: str
    sender: str
    text: str


class JsonlSource:
    """One JSON object per line: {"id", "thread", "sender", "text"}."""

    name = "jsonl"

    def __init__(self, path: str):
        self.path = path
        self.unreadable = 0  # lines the last pass could not read

    def since(self, last_id: Optional[str]) -> Iterator[Message]:
        self.unreadable = 0
        if not os.path.exists(self.path):
            return
        with open(self.path) as f:
            for line in f:
                if not line.endswith("\n"):
                    return  # still being written; the next pass reads it
                if not line.strip():
                    continue
                try:
                    m = Message(**json.loads(line))
                    new = last_id is None or int(m.id) > int(last_id)
                    int(m.id)
                except (ValueError, TypeError):
                    self.unreadable += 1  # one bad line must not hide the messages after it
                    continue
                if new:
                    yield m


class JsonlChannel:
    """Appends outbound messages to a file. Replace with your real channel."""

    def __init__(self, path: str):
        self.path = path

    def send(self, thread: str, text: str) -> None:
        with open(self.path, "a") as f:
            f.write(json.dumps({"thread": thread, "text": text}) + "\n")
