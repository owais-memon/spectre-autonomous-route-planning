import os
import sys
import json
import uuid
import glob
import time
import argparse
from datetime import datetime
from typing import List, Optional

# Ensure src is in path
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from spectre.common.schemas import Task, TaskStatus

class MasterAgent:
    def __init__(self, data_dir: str = "data"):
        self.data_dir = data_dir
        self.tasks_dir = os.path.join(data_dir, "tasks")
        self.queue_dir = os.path.join(self.tasks_dir, "queue")
        self.processing_dir = os.path.join(self.tasks_dir, "processing")
        self.verification_dir = os.path.join(self.tasks_dir, "verification")
        self.completed_dir = os.path.join(self.tasks_dir, "completed")
        
        # Ensure directories exist (redundant but safe)
        for d in [self.queue_dir, self.processing_dir, self.verification_dir, self.completed_dir]:
            os.makedirs(d, exist_ok=True)

    def create_task(self, module: str, domain: str, description: str, priority: str = "medium") -> Task:
        task_id = f"T-{uuid.uuid4().hex[:8]}"
        trace_id = f"trace-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:6]}"
        
        task = Task(
            task_id=task_id,
            trace_id=trace_id,
            module=module,
            domain=domain,
            type="feature",
            priority=priority,
            description=description, # Note: Added description field to schema if not present, or handled as extra
            status=TaskStatus.CREATED
        )
        
        # Save to queue
        self._save_task(task, self.queue_dir)
        print(f"[Master] Created task {task_id}: {description}")
        return task

    def list_tasks(self, status: Optional[str] = None):
        # Implementation to list tasks from all dirs or specific based on status
        pass

    def _save_task(self, task: Task, directory: str):
        file_path = os.path.join(directory, f"{task.task_id}.json")
        with open(file_path, "w") as f:
            f.write(task.model_dump_json(indent=2))

    def monitor(self):
        print("[Master] Monitoring task queues...")
        while True:
            # Check for completed tasks
            # Check for verification results
            # For now, just print stats every 5 seconds
            queue_count = len(glob.glob(os.path.join(self.queue_dir, "*.json")))
            processing_count = len(glob.glob(os.path.join(self.processing_dir, "*.json")))
            verification_count = len(glob.glob(os.path.join(self.verification_dir, "*.json")))
            completed_count = len(glob.glob(os.path.join(self.completed_dir, "*.json")))
            
            print(f"[Master] Status - Queue: {queue_count}, Processing: {processing_count}, Verification: {verification_count}, Completed: {completed_count}")
            time.sleep(5)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Spectre Master Agent")
    parser.add_argument("--create", action="store_true", help="Create a new task")
    parser.add_argument("--module", type=str, default="planning", help="Target module")
    parser.add_argument("--desc", type=str, default="Implement A* search", help="Task description")
    parser.add_argument("--monitor", action="store_true", help="Monitor task queues")
    
    args = parser.parse_args()
    
    agent = MasterAgent()
    
    if args.create:
        agent.create_task(module=args.module, domain="route-planning", description=args.desc)
    elif args.monitor:
        agent.monitor()
    else:
        parser.print_help()
