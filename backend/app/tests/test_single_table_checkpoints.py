"""验证单表检查点的持久化、写入合并及旧数据迁移。"""

import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.base import empty_checkpoint
from langgraph.checkpoint.serde.types import ERROR
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send
from typing import Annotated, TypedDict
import operator
from psycopg import sql
from psycopg.types.json import Jsonb

from backend.app.db.checkpoints import PostgresCheckpointer, close_checkpointers
from backend.app.db.database import get_connection


class SingleTableCheckpointTests(unittest.TestCase):
    def setUp(self):
        self.saver = PostgresCheckpointer()
        self.config = {"configurable": {"thread_id": "single-" + uuid.uuid4().hex, "checkpoint_ns": ""}}

    def save(self, config=None, **values):
        checkpoint = empty_checkpoint()
        checkpoint["channel_values"] = values
        checkpoint["channel_versions"] = {key: 1 for key in values}
        config = self.saver.put(config or self.config, checkpoint, {"source": "loop", "step": 1},
                                checkpoint["channel_versions"])
        return config

    def test_messages_and_tool_results_restore_using_only_one_table(self):
        config = self.save(messages=[HumanMessage(content="订酒店"),
            AIMessage(content="", tool_calls=[{"id": "call-1", "name": "book_hotel", "args": {}}]),
            ToolMessage(content="订单 H100", tool_call_id="call-1")])
        close_checkpointers()
        restored = PostgresCheckpointer().get_tuple(config)
        self.assertEqual(restored.checkpoint["channel_values"]["messages"][-1].tool_call_id, "call-1")
        with get_connection() as conn:
            tables = {row[0] for row in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname='travel'")}
        self.assertIn("graph_checkpoints", tables)
        self.assertTrue(tables.isdisjoint({"checkpoints", "checkpoint_blobs", "checkpoint_writes", "checkpoint_migrations"}))

    def test_writes_before_checkpoint_are_hidden_then_preserved(self):
        checkpoint = empty_checkpoint()
        config = {"configurable": {**self.config["configurable"], "checkpoint_id": checkpoint["id"]}}
        self.saver.put_writes(config, [("messages", ToolMessage(content="已执行", tool_call_id="call-1"))], "tool")
        self.assertIsNone(self.saver.get_tuple(self.config))
        self.assertEqual(list(self.saver.list(self.config)), [])
        self.saver.put(self.config, checkpoint, {"step": 1}, {})
        result = self.saver.get_tuple(config)
        self.assertEqual(result.pending_writes[0][2].content, "已执行")

    def test_duplicate_writes_preserve_results_and_update_errors(self):
        config = self.save()
        self.saver.put_writes(config, [("messages", "first"), (ERROR, "old")], "task")
        self.saver.put_writes(config, [("messages", "second"), (ERROR, "new")], "task")
        result = {channel: value for _, channel, value in self.saver.get_tuple(config).pending_writes}
        self.assertEqual(result, {"messages": "first", ERROR: "new"})

    def test_concurrent_tasks_do_not_lose_writes(self):
        config = self.save()
        with ThreadPoolExecutor(max_workers=8) as executor:
            list(executor.map(lambda index: self.saver.put_writes(config, [("result", index)], f"task-{index}"), range(24)))
        self.assertEqual({value for _, _, value in self.saver.get_tuple(config).pending_writes}, set(range(24)))

    def test_history_filters_and_namespaces_remain_isolated(self):
        first = self.save(value="first")
        second = self.save(first, value="second")
        other = {"configurable": {**self.config["configurable"], "checkpoint_ns": "child"}}
        self.save(other, value="child")
        self.assertEqual(self.saver.get_tuple(self.config).checkpoint["channel_values"]["value"], "second")
        self.assertEqual(self.saver.get_tuple(second).parent_config, first)
        self.assertEqual([row.config for row in self.saver.list(self.config, before=second)], [first])
        self.assertEqual(list(self.saver.list(self.config, filter={"step": 99})), [])
        self.assertEqual(len(list(self.saver.list(self.config, limit=1))), 1)
        self.assertEqual(list(self.saver.list(self.config, limit=0)), [])
        self.assertEqual(self.saver.get_tuple(other).checkpoint["channel_values"]["value"], "child")

    def test_parallel_send_tasks_resume_after_reconstruction(self):
        class FanoutState(TypedDict):
            values: Annotated[list, operator.add]

        builder = StateGraph(FanoutState)
        builder.add_node("dispatch", lambda state: {})
        builder.add_node("worker", lambda state: {"values": [state["item"]]})
        builder.add_edge(START, "dispatch")
        builder.add_conditional_edges("dispatch", lambda state: [Send("worker", {"item": 1}), Send("worker", {"item": 2})])
        builder.add_edge("worker", END)
        graph = builder.compile(checkpointer=self.saver, interrupt_before=["worker"])
        graph.invoke({"values": []}, self.config)
        close_checkpointers()
        graph = builder.compile(checkpointer=PostgresCheckpointer(), interrupt_before=["worker"])
        self.assertEqual(sorted(graph.invoke(None, self.config)["values"]), [1, 2])

    def test_unmigrated_database_is_not_silently_used_as_empty_state(self):
        close_checkpointers()
        with get_connection() as conn:
            conn.execute("CREATE TABLE checkpoint_migrations (v INTEGER PRIMARY KEY)")
        try:
            with self.assertRaisesRegex(RuntimeError, "migrate_checkpoints"):
                self.saver.get_tuple(self.config)
        finally:
            close_checkpointers()
            with get_connection() as conn:
                conn.execute("DROP TABLE checkpoint_migrations")

    def test_delete_thread_removes_all_namespaces_and_preserves_other_threads(self):
        config = self.save(value="main")
        self.saver.put_writes(config, [("result", 1)], "task")
        self.save({"configurable": {**self.config["configurable"], "checkpoint_ns": "child"}}, value="child")
        other = self.save({"configurable": {"thread_id": uuid.uuid4().hex}}, value="other")
        self.saver.delete_thread(self.config["configurable"]["thread_id"])
        self.assertEqual(list(self.saver.list({"configurable": {"thread_id": self.config["configurable"]["thread_id"]}})), [])
        self.assertEqual(self.saver.get_tuple(other).checkpoint["channel_values"]["value"], "other")


class CheckpointMigrationTests(unittest.TestCase):
    def setUp(self):
        self.conn = get_connection(rows_as_dict=True)
        self.schema = "checkpoint_migration_" + uuid.uuid4().hex
        self.conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(self.schema)))
        self.conn.execute(sql.SQL("SET LOCAL search_path TO {}").format(sql.Identifier(self.schema)))
        self.conn.execute("""
            CREATE TABLE checkpoint_migrations (v INTEGER PRIMARY KEY);
            CREATE TABLE checkpoints (thread_id TEXT, checkpoint_ns TEXT, checkpoint_id TEXT,
                parent_checkpoint_id TEXT, checkpoint JSONB, metadata JSONB,
                PRIMARY KEY (thread_id,checkpoint_ns,checkpoint_id));
            CREATE TABLE checkpoint_blobs (thread_id TEXT,checkpoint_ns TEXT,channel TEXT,
                version TEXT,type TEXT,blob BYTEA,PRIMARY KEY(thread_id,checkpoint_ns,channel,version));
            CREATE TABLE checkpoint_writes (thread_id TEXT,checkpoint_ns TEXT,checkpoint_id TEXT,
                task_id TEXT,task_path TEXT,idx INTEGER,channel TEXT,type TEXT,blob BYTEA,
                PRIMARY KEY(thread_id,checkpoint_ns,checkpoint_id,task_id,idx));
        """, prepare=False)
        self.saver = PostgresCheckpointer(conn=self.conn)
        self.checkpoint = empty_checkpoint()
        self.checkpoint["channel_versions"] = {"messages": "0001"}
        self.key = ("legacy-thread", "", self.checkpoint["id"])
        self.conn.execute("INSERT INTO checkpoints VALUES (%s,%s,%s,NULL,%s,%s)",
                          (*self.key, Jsonb(self.checkpoint), Jsonb({"source": "loop", "step": 2})))
        value_type, data = self.saver.serde.dumps_typed([HumanMessage(content="迁移消息")])
        self.conn.execute("INSERT INTO checkpoint_blobs VALUES (%s,%s,'messages','0001',%s,%s)",
                          (*self.key[:2], value_type, data))
        value_type, data = self.saver.serde.dumps_typed(ToolMessage(content="订单 H101", tool_call_id="call-1"))
        self.conn.execute("INSERT INTO checkpoint_writes VALUES (%s,%s,%s,'tool','node/path',7,'messages',%s,%s)",
                          (*self.key, value_type, data))

    def tearDown(self):
        self.conn.rollback()
        self.conn.close()

    def test_migration_preserves_ids_blobs_and_write_indices_then_removes_old_tables(self):
        from backend.app.scripts.migrate_checkpoints import migrate_checkpoints
        result = migrate_checkpoints(self.conn)
        self.assertEqual(result["checkpoints"], 1)
        self.assertEqual(result["writes"], 1)
        restored = self.saver.get_tuple({"configurable": {"thread_id": "legacy-thread"}})
        self.assertEqual(restored.checkpoint["id"], self.checkpoint["id"])
        self.assertEqual(restored.checkpoint["channel_values"]["messages"][0].content, "迁移消息")
        self.assertEqual(restored.pending_writes[0][2].content, "订单 H101")
        row = self.conn.execute("SELECT pending_writes FROM graph_checkpoints").fetchone()
        self.assertEqual(row["pending_writes"]["tool"]["7"]["task_path"], "node/path")
        tables = {row["tablename"] for row in self.conn.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname=%s", (self.schema,))}
        self.assertEqual(tables, {"graph_checkpoints"})
        self.assertEqual(migrate_checkpoints(self.conn)["checkpoints"], 0)

    def test_conflicting_target_rolls_back_and_keeps_all_old_tables(self):
        from backend.app.db.checkpoints import setup_checkpoint_table
        from backend.app.scripts.migrate_checkpoints import migrate_checkpoints
        setup_checkpoint_table(self.conn)
        self.saver.put({"configurable": {"thread_id": "new-thread"}}, empty_checkpoint(), {}, {})
        with self.assertRaisesRegex(ValueError, "非空"):
            migrate_checkpoints(self.conn)
        self.assertEqual(self.conn.execute("SELECT count(*) AS count FROM checkpoints").fetchone()["count"], 1)
        self.assertEqual(self.conn.execute("SELECT count(*) AS count FROM checkpoint_writes").fetchone()["count"], 1)

    def test_corrupt_channel_blob_aborts_before_dropping_old_tables(self):
        from backend.app.scripts.migrate_checkpoints import migrate_checkpoints
        self.conn.execute("UPDATE checkpoint_blobs SET blob=%s", (b'\xc1',))
        with self.assertRaisesRegex(ValueError, "通道数据"):
            migrate_checkpoints(self.conn)
        self.assertEqual(self.conn.execute("SELECT count(*) AS count FROM checkpoints").fetchone()["count"], 1)

    def test_parent_send_tasks_and_orphan_writes_are_preserved(self):
        from backend.app.scripts.migrate_checkpoints import migrate_checkpoints
        value_type, data = self.saver.serde.dumps_typed(Send("worker", {"item": 9}))
        self.conn.execute("INSERT INTO checkpoint_writes VALUES (%s,%s,%s,'dispatch','path',0,%s,%s,%s)",
                          (*self.key, "__pregel_tasks", value_type, data))
        child = empty_checkpoint()
        self.conn.execute("INSERT INTO checkpoints VALUES (%s,%s,%s,%s,%s,%s)",
                          (*self.key[:2], child["id"], self.key[2], Jsonb(child), Jsonb({"step": 3})))
        value_type, data = self.saver.serde.dumps_typed("orphan result")
        self.conn.execute("INSERT INTO checkpoint_writes VALUES ('orphan','','missing','task','',0,'result',%s,%s)",
                          (value_type, data))
        result = migrate_checkpoints(self.conn)
        self.assertEqual(result["writes"], 3)
        restored = self.saver.get_tuple({"configurable": {"thread_id": "legacy-thread", "checkpoint_id": child["id"]}})
        self.assertEqual(restored.checkpoint["pending_sends"][0], Send("worker", {"item": 9}))
        self.assertIsNone(self.saver.get_tuple({"configurable": {"thread_id": "orphan"}}))

    def test_failed_drop_rolls_back_all_migration_changes(self):
        from backend.app.scripts.migrate_checkpoints import migrate_checkpoints
        from psycopg.errors import DependentObjectsStillExist
        self.conn.execute("CREATE VIEW dependent_checkpoints AS SELECT checkpoint_id FROM checkpoints")
        with self.assertRaises(DependentObjectsStillExist):
            migrate_checkpoints(self.conn)
        self.assertEqual(self.conn.execute("SELECT count(*) AS count FROM checkpoint_writes").fetchone()["count"], 1)
        self.assertEqual(self.conn.execute("SELECT to_regclass('graph_checkpoints') AS name").fetchone()["name"], None)
