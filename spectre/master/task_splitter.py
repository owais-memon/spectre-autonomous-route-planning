from typing import List, Dict, Any
import uuid
from spectre.common.schemas import TaskAssignment, TaskStatus, TaskType, TaskPriority

class TaskSplitter:
    """
    Splits complex tasks into smaller subtasks based on heuristics.
    """
    
    COMPLEXITY_THRESHOLD = 20

    def split_task(self, task: TaskAssignment) -> List[TaskAssignment]:
        """
        Takes a task assignment and returns a list of subtasks if it needs splitting,
        otherwise returns the original task as a single-item list.
        """
        if task.complexity_score <= self.COMPLEXITY_THRESHOLD:
            return [task]
            
        # Naive splitting logic: split into 2 subtasks for now
        # In a real system, this would analyze code references or dependencies
        
        subtasks = []
        num_splits = 2 # Simplified logic
        
        base_complexity = task.complexity_score // num_splits
        base_time = task.estimated_time_seconds // num_splits
        
        for i in range(num_splits):
            subtask_id = f"{task.task_id}-part{i+1}"
            
            subtask = TaskAssignment(
                task_id=subtask_id,
                trace_id=task.trace_id,
                project=task.project,
                module=task.module,
                domain=task.domain,
                type=task.type,
                priority=task.priority,
                estimated_time_seconds=base_time,
                complexity_score=base_complexity,
                base_branch=task.base_branch,
                acceptance_criteria=task.acceptance_criteria, # simplified, copied
                env=task.env,
                assigned_to="pending",
                status=TaskStatus.CREATED
            )
            subtasks.append(subtask)
            
        return subtasks
