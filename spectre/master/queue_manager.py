import asyncio
import logging
import json
import os
import aio_pika
from typing import Optional
from datetime import datetime
from spectre.common.schemas import TaskAssignment

logger = logging.getLogger(__name__)

class QueueManager:
    def __init__(self, amqp_url: str = "amqp://guest:guest@localhost:5672/"):
        self.amqp_url = amqp_url
        self.connection: Optional[aio_pika.Connection] = None
        self.channel: Optional[aio_pika.Channel] = None
        self.task_queue: Optional[aio_pika.Queue] = None
        
        # Determine mode
        self.is_file_mode = os.environ.get("QUEUE_MODE", "amqp") == "file" or amqp_url.startswith("file://")
        if self.is_file_mode:
            # If amqp_url is file://path, use that path, else default to data/tasks/queue
            if amqp_url.startswith("file://"):
                self.file_queue_dir = amqp_url.replace("file://", "")
            else:
                self.file_queue_dir = os.environ.get("FILE_QUEUE_DIR", "data/tasks/queue")
            logger.info(f"QueueManager initialized in FILE mode. Dir: {self.file_queue_dir}")

    async def connect(self):
        if self.is_file_mode:
            os.makedirs(self.file_queue_dir, exist_ok=True)
            logger.info(f"File-based queue ready at {self.file_queue_dir}")
            return

        try:
            self.connection = await aio_pika.connect_robust(self.amqp_url)
            self.channel = await self.connection.channel()
            
            # Declare the task queue
            self.task_queue = await self.channel.declare_queue(
                "task_queue", durable=True
            )
            logger.info("Connected to RabbitMQ and declared task_queue")
        except Exception as e:
            logger.error(f"Failed to connect to RabbitMQ: {e}")
            raise

    async def publish_task(self, task: TaskAssignment):
        if self.is_file_mode:
            await self._publish_file(task)
            return

        if not self.channel:
            raise RuntimeError("QueueManager not connected")

        message_body = self._serialize_task(task)

        message = aio_pika.Message(
            body=message_body,
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT
        )

        await self.channel.default_exchange.publish(
            message, routing_key="task_queue"
        )
        logger.info(f"Published task {task.task_id} to AMQP queue")

    async def _publish_file(self, task: TaskAssignment):
        """Writes task to file queue directory."""
        filename = f"{task.task_id}.json"
        filepath = os.path.join(self.file_queue_dir, filename)
        
        # Convert TaskAssignment (RabbitMQ schema) to Task (FileWorker schema)
        # This bridging is necessary because FileWorker expects the 'Task' schema
        # but Master uses 'TaskAssignment'.
        # We'll use the common fields and let FileWorker adapt if needed,
        # or we explicitly map typical fields.
        
        # Note: FileWorker expects: 
        # task_id, trace_id, project, module, domain, type, priority, description, 
        # estimated_time_seconds, complexity_score, base_branch, acceptance_criteria, status
        
        # TaskAssignment has almost all of these.
        
        data = task.model_dump()
        # Ensure it looks like what FileWorker expects (Task schema)
        # If 'description' is missing in TaskAssignment, we might add a placeholder if strict
        if "description" not in data:
            data["description"] = f"Task {task.task_id} for {task.module}"
            
        with open(filepath, "w") as f:
            json.dump(data, f, indent=2)
            
        logger.info(f"Published task {task.task_id} to file queue: {filepath}")

    def _serialize_task(self, task: TaskAssignment) -> bytes:
        try:
            return task.model_dump_json().encode()
        except AttributeError:
             return task.json().encode()

    async def close(self):
        if self.is_file_mode:
            logger.info("File queue manager closed (noop).")
            return

        if self.connection:
            await self.connection.close()
            logger.info("Closed RabbitMQ connection")
