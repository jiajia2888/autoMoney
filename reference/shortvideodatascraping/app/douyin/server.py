"""Optional DOUYIN-only scheduler, for development alongside the WeChat server."""
import asyncio
from contextlib import asynccontextmanager, suppress


def create_app():
    from app.main import create_app as create_workbench
    app = create_workbench(start_worker=False)
    app.state.workbench_mode = "standalone"
    original_lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(app):
        async with original_lifespan(app):
            runner = asyncio.create_task(app.state.douyin.worker.run())
            try:
                yield
            finally:
                runner.cancel()
                with suppress(asyncio.CancelledError):
                    await runner

    app.router.lifespan_context = lifespan
    return app
