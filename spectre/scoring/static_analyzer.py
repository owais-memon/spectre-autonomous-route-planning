import os
import glob
from typing import Dict, Any
from radon.complexity import cc_visit, cc_rank
from radon.raw import analyze
from radon.metrics import mi_visit

class StaticAnalyzer:
    def analyze(self, path: str) -> Dict[str, Any]:
        """
        Analyzes the code at the given path for cyclomatic complexity,
        maintainability index, and raw metrics (LOC).
        """
        if not os.path.exists(path):
             return {
                "loc": 0,
                "cyclomatic_complexity": 0,
                "maintainability_index": 0
            }

        total_loc = 0
        total_complexity = 0
        total_mi = 0
        file_count = 0

        # Recursively find all python files
        if os.path.isdir(path):
            files = glob.glob(os.path.join(path, "**/*.py"), recursive=True)
        else:
             files = [path]

        for file_path in files:
            try:
                with open(file_path, "r", encoding="utf-8") as f:
                    code = f.read()

                # Raw Metrics (LOC)
                raw = analyze(code)
                total_loc += raw.loc

                # Cyclomatic Complexity
                blocks = cc_visit(code)
                complexity = sum(block.complexity for block in blocks)
                total_complexity += complexity

                # Maintainability Index
                mi = mi_visit(code, multi=True)
                total_mi += mi
                
                file_count += 1
            except Exception as e:
                print(f"Error analyzing {file_path}: {e}")

        avg_mi = (total_mi / file_count) if file_count > 0 else 0
        avg_complexity = (total_complexity / file_count) if file_count > 0 else 0

        return {
            "loc": total_loc,
            "cyclomatic_complexity_avg": avg_complexity,
            "maintainability_index_avg": avg_mi,
            "file_count": file_count
        }
