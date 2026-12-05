import asyncio
import logging
import json
from typing import Optional
from spectre.common.schemas import TaskAssignment

logger = logging.getLogger(__name__)

class MockQueueManager:
    def __init__(self, amqp_url: str = "mock://"):
        self.amqp_url = amqp_url
        self.queue = asyncio.Queue()
        self.is_connected = False

    async def connect(self):
        self.is_connected = True
        logger.info("Connected to MockQueueManager")

    async def publish_task(self, task: TaskAssignment):
        if not self.is_connected:
            raise RuntimeError("MockQueueManager not connected")
        
        await self.queue.put(task)
        logger.info(f"Published task {task.task_id} to mock queue")

    async def consume(self):
        """Helper for test consumer"""
        if not self.is_connected:
            raise RuntimeError("MockQueueManager not connected")
        return await self.queue.get()

    async def close(self):
        self.is_connected = False
        logger.info("Closed MockQueueManager")
