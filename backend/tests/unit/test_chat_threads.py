"""Threads chat và tạo việc từ tin nhắn (hàm thuần)."""

from __future__ import annotations

import pytest
from vita_erp.modules.collab.domain import chat as ch
from vita_erp.vita_core.errors import InvalidArgumentError


def mk(seq: int, sender: str, parent: int = 0, body: str = "x") -> ch.ThreadMsg:
    return ch.ThreadMsg(seq, sender, parent, body)


def test_thread_parent_rules() -> None:
    top = {1: 0, 2: 0, 3: 1}
    assert ch.thread_parent(0, top) == 0
    assert ch.thread_parent(2, top) == 2
    with pytest.raises(InvalidArgumentError):
        ch.thread_parent(9, top)  # không tồn tại
    with pytest.raises(InvalidArgumentError):
        ch.thread_parent(3, top)  # không lồng luồng


def test_summaries_only_threads_with_replies_sorted_by_activity() -> None:
    msgs = [mk(1, "a"), mk(2, "b"), mk(3, "b", 1), mk(4, "a", 1), mk(5, "c", 2), mk(6, "a")]
    out = ch.thread_summaries(msgs, "a", last_read_seq=0)
    assert [t.root_seq for t in out] == [2, 1]  # luồng 2 có trả lời mới nhất (seq 5)
    t1 = out[1]
    assert (t1.replies, t1.last_seq, t1.participants) == (2, 4, ("a", "b"))
    assert t1.unread == 1  # chỉ trả lời của b; trả lời của chính a không tính
    assert ch.thread_summaries([mk(1, "a"), mk(2, "b")], "a", 0) == ()


def test_unread_respects_read_mark() -> None:
    msgs = [mk(1, "a"), mk(2, "b", 1), mk(3, "b", 1)]
    assert ch.thread_summaries(msgs, "a", 2)[0].unread == 1
    assert ch.thread_summaries(msgs, "a", 3)[0].unread == 0


def test_orphan_reply_ignored() -> None:
    assert ch.thread_summaries([mk(5, "a", 99)], "a", 0) == ()


def test_task_title_and_key() -> None:
    assert ch.task_title("\n  Gọi lại khách ABC  \nchi tiết") == "Gọi lại khách ABC"
    assert len(ch.task_title("x" * 300)) == 140
    with pytest.raises(InvalidArgumentError):
        ch.task_title("  \n ")
    assert ch.task_key("CH1", 7) == "chat:CH1:7"
