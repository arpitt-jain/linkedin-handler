"""Thread-safe progress tracker for asynchronous GitHub repository analysis jobs."""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Literal

from handler_app.schemas import GitHubAnalyzeResponse

ANALYSIS_STAGES: list[tuple[str, str, str]] = [
    ("fetching_repository", "Fetching Repository", "Retrieving repository metadata and releases from GitHub API."),
    ("reading_readme", "Reading README", "Extracting and compacting repository documentation."),
    ("inspecting_technologies", "Inspecting Technologies", "Identifying languages, topics, and project file structure."),
    ("analyzing_project", "Analysing Project", "Running local Ollama qwen3.5:4b Project Intelligence extraction."),
    ("generating_post", "Generating LinkedIn Post", "Preparing an evidence-grounded LinkedIn announcement."),
    ("preparing_draft", "Preparing Draft", "Formatting LinkedIn text, hashtags, and saving draft."),
]


@dataclass
class AnalysisJobState:
    job_id: str
    repo_url: str
    status: Literal["running", "completed", "failed"] = "running"
    stage_key: str = "fetching_repository"
    stage_label: str = "Fetching Repository"
    description: str = "Retrieving repository metadata and releases from GitHub API."
    step_index: int = 1
    total_steps: int = len(ANALYSIS_STAGES)
    started_monotonic: float = field(default_factory=time.monotonic)
    finished_monotonic: float | None = None
    error_code: str | None = None
    error_message: str | None = None
    result: GitHubAnalyzeResponse | None = None

    def elapsed_seconds(self) -> float:
        end = self.finished_monotonic if self.finished_monotonic is not None else time.monotonic()
        return round(max(0.0, end - self.started_monotonic), 1)


class GitHubAnalysisProgressStore:
    """In-memory store tracking live stage transitions for GitHub analysis jobs."""

    def __init__(self, *, max_jobs: int = 100) -> None:
        self._lock = threading.Lock()
        self._jobs: dict[str, AnalysisJobState] = {}
        self._max_jobs = max_jobs

    def create_job(self, repo_url: str) -> AnalysisJobState:
        with self._lock:
            if len(self._jobs) >= self._max_jobs:
                oldest_key = next(iter(self._jobs))
                del self._jobs[oldest_key]
            job_id = str(uuid.uuid4())
            state = AnalysisJobState(job_id=job_id, repo_url=repo_url)
            self._jobs[job_id] = state
            return state

    def update_stage(
        self,
        job_id: str,
        stage_key: str,
        stage_label: str | None = None,
        description: str | None = None,
        step_index: int | None = None,
    ) -> None:
        with self._lock:
            state = self._jobs.get(job_id)
            if state is None:
                return
            stage_lookup = {
                key: (idx + 1, label, desc)
                for idx, (key, label, desc) in enumerate(ANALYSIS_STAGES)
            }
            default_step, default_label, default_desc = stage_lookup.get(
                stage_key, (state.step_index, stage_key, state.description)
            )
            state.stage_key = stage_key
            state.stage_label = stage_label or default_label
            state.description = description or default_desc
            state.step_index = step_index or default_step

    def mark_completed(self, job_id: str, result: GitHubAnalyzeResponse) -> None:
        with self._lock:
            state = self._jobs.get(job_id)
            if state is None:
                return
            state.status = "completed"
            state.stage_key = "completed"
            state.stage_label = "Draft Ready"
            state.description = result.message
            state.step_index = state.total_steps
            state.finished_monotonic = time.monotonic()
            state.result = result

    def mark_failed(self, job_id: str, *, code: str, message: str) -> None:
        with self._lock:
            state = self._jobs.get(job_id)
            if state is None:
                return
            state.status = "failed"
            state.stage_key = "failed"
            state.stage_label = "Failed"
            state.description = message
            state.finished_monotonic = time.monotonic()
            state.error_code = code
            state.error_message = message

    def get_job(self, job_id: str) -> AnalysisJobState | None:
        with self._lock:
            state = self._jobs.get(job_id)
            if state is None:
                return None
            return AnalysisJobState(
                job_id=state.job_id,
                repo_url=state.repo_url,
                status=state.status,
                stage_key=state.stage_key,
                stage_label=state.stage_label,
                description=state.description,
                step_index=state.step_index,
                total_steps=state.total_steps,
                started_monotonic=state.started_monotonic,
                finished_monotonic=state.finished_monotonic,
                error_code=state.error_code,
                error_message=state.error_message,
                result=state.result,
            )


progress_store = GitHubAnalysisProgressStore()
