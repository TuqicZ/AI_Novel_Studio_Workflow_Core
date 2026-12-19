from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
import json
from pathlib import Path

from fastapi import FastAPI
from starlette.concurrency import run_in_threadpool

from backend.task_service import TaskService, task_options
from backend.video.pipeline import VideoPipeline
from backend.workflow.importer import WorkflowImporter
from database.db import init_db
from database.task_store import TaskStore

from .dependencies import public_task, submit_task
from .routes import catalog, imports, pages, tasks, video

ROOT = Path(__file__).resolve().parents[2]


def create_app(root=None, settings=None, *, executor_factory=ThreadPoolExecutor,
               task_store=None, task_service=None, database_path=None):
    """Build the FastAPI application without filesystem or executor side effects.

    Production state is created inside the lifespan handler. Tests can inject a
    temporary root, a custom task store/database, an executor factory or an
    already-running task service; an injected service keeps its own lifecycle.
    """
    project_root = Path(root or ROOT).resolve()
    database_file = Path(database_path) if database_path is not None else project_root / 'database/studio.db'

    @asynccontextmanager
    async def lifespan(application):
        config_path = project_root / 'config/settings.json'
        configuration = settings if settings is not None else (
            json.loads(config_path.read_text(encoding='utf-8')) if config_path.exists() else {}
        )

        def import_worker(inputs, progress):
            return WorkflowImporter(project_root, settings=configuration).run(
                Path(inputs['path']), inputs['book_name'], episodes=inputs['episodes'], progress=progress,
            )

        def video_worker(inputs, progress):
            return VideoPipeline(project_root, settings=configuration).run(Path(inputs['path']), progress=progress)

        owns_service = task_service is None
        store = task_store if task_store is not None else (
            task_service.store if task_service is not None else TaskStore(project_root / 'database/tasks.db')
        )
        if owns_service:
            service = TaskService(store, {'import': import_worker, 'video': video_worker},
                                  executor_factory=executor_factory, **task_options(configuration))
            service.start()
        else:
            service = task_service
        try:
            init_db(database_file)
            for folder in ('logs', 'novels/input', 'episodes'):
                (project_root / folder).mkdir(parents=True, exist_ok=True)
            application.state.task_store = store
            application.state.task_service = service
            application.state.database_path = database_file
            yield
        finally:
            if owns_service:
                await run_in_threadpool(service.shutdown)

    application = FastAPI(title='AI Novel Studio Workflow Core', version='1.0', lifespan=lifespan)
    application.state.root = project_root
    for module in (pages, imports, video, tasks, catalog):
        application.include_router(module.router)
    return application


app = create_app()
