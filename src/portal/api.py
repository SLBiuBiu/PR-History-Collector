import json
import math
import os
from contextlib import contextmanager
from pathlib import Path

import uvicorn
from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from collector.repo_config import parse_repo
from core.history import History
from providers.storage import make_store
from rules_miner.rules_store import _verified, approve_rules, approved_rules

from .auth import Auth, Input, admin, require
from .jobs import COMMANDS, enqueue, local_runner
from .kubernetes import KubernetesRunner
from .settings import environment, save, settings, storage
from .state import State


class Repository(Input):
    repo: str
    mine: bool = False
    selected: bool = True


class Run(Input):
    action: str
    repo: str


class Approval(Input):
    rules_hash: str


def canonical(repo):
    try:
        if not repo.isascii() or repo.count("/") != 1:
            raise ValueError
        return "/".join(parse_repo(repo))
    except ValueError:
        raise HTTPException(422, "Enter a GitHub repository as owner/name") from None


def configured(db, repo):
    row = db.execute("SELECT * FROM repos WHERE repo=?", (canonical(repo),)).fetchone()
    if not row:
        raise HTTPException(404, "Repository not configured")
    return row


@contextmanager
def history_for(repos):
    try:
        yield History(make_store(storage()), repos)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(503, "Check storage settings and permissions") from None


def create_app(runner=None):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    state = State()
    if runner is None:
        mode = os.getenv("PORTAL_RUNNER", "local")
        if mode not in {"local", "kubernetes"}:
            raise ValueError("Unknown PORTAL_RUNNER")
        runner = KubernetesRunner() if mode == "kubernetes" else local_runner
    if hasattr(runner, "reconcile"):
        runner.reconcile(state)
    app.state.auth = auth = Auth(state)

    @app.middleware("http")
    async def origin_check(request: Request, call_next):
        origin = request.headers.get("origin")
        expected = auth.origin or str(request.base_url).rstrip("/")
        if request.method != "GET" and (
            origin and origin != expected or request.headers.get("sec-fetch-site") == "cross-site"
        ):
            return JSONResponse({"detail": "Invalid origin"}, 403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    @app.exception_handler(RequestValidationError)
    def invalid(request, error):
        message = "Invalid request. Check required fields and types."
        if request.url.path in {"/api/login", "/api/bootstrap"}:
            message = "Username must be 1–64 ASCII letters, digits or ._- and password must be 12–256 characters."
        return JSONResponse({"detail": message}, 422)

    auth.register(app)

    @app.get("/healthz")
    def health():
        return {"ok": True}

    @app.get("/api/repos", dependencies=[Depends(require)])
    def repositories():
        with state.connect() as db:
            return [
                dict(repo=row["repo"], mine=bool(row["mine"]), selected=bool(row["selected"]))
                for row in db.execute("SELECT * FROM repos ORDER BY repo")
            ]

    @app.post("/api/repos", dependencies=[Depends(admin)])
    def upsert(body: Repository):
        body.repo = canonical(body.repo)
        with state.connect() as db:
            if body.selected:
                db.execute("UPDATE repos SET selected=0")
            db.execute("INSERT OR REPLACE INTO repos VALUES(?,?,?)", (body.repo, body.mine, body.selected))
        return body

    @app.delete("/api/repos/{owner}/{name}", dependencies=[Depends(admin)])
    def remove(owner: str, name: str):
        with state.connect() as db:
            repo = configured(db, f"{owner}/{name}")["repo"]
            db.execute("DELETE FROM repos WHERE repo=?", (repo,))
        return {"repo": repo}

    @app.get("/api/settings", dependencies=[Depends(require)])
    def options():
        with state.connect() as db:
            return settings(db)

    @app.put("/api/settings", dependencies=[Depends(admin)])
    def update(body: dict[str, str]):
        with state.connect() as db:
            save(db, body)
            return settings(db)

    @app.get("/api/runs", dependencies=[Depends(require)])
    def runs():
        if hasattr(runner, "reconcile"):
            runner.reconcile(state)
        with state.connect() as db:
            return [
                dict(row)
                for row in db.execute("SELECT runs.* FROM runs JOIN repos USING(repo) ORDER BY id DESC LIMIT 100")
            ]

    @app.post("/api/runs", status_code=202, dependencies=[Depends(admin)])
    def run(body: Run, background: BackgroundTasks):
        if body.action not in COMMANDS:
            raise HTTPException(422, "Unknown action")
        with state.connect() as db:
            repo = configured(db, body.repo)
            if body.action.endswith("mine") and not repo["mine"]:
                raise HTTPException(409, "Enable mining for this repository")
            config = settings(db)
        if missing := config["missing"][body.action]:
            raise HTTPException(422, "Check " + ", ".join(missing))
        env = environment(body.action, repo["repo"], config)
        return enqueue(state, background, runner, body.action, repo["repo"], env)

    @app.get("/api/repos/{owner}/{name}/rules", dependencies=[Depends(require)])
    def rules(owner: str, name: str):
        with state.connect() as db:
            repo = configured(db, f"{owner}/{name}")["repo"]
        with history_for([repo]) as history:
            doc = _verified(history, repo)
            if doc:
                doc["approved"] = bool(approved_rules(history, repo))
            return doc

    @app.post("/api/repos/{owner}/{name}/rules/approve", dependencies=[Depends(admin)])
    def approve(owner: str, name: str, body: Approval):
        with state.connect() as db:
            repo = configured(db, f"{owner}/{name}")["repo"]
        with history_for([repo]) as history:
            try:
                approve_rules(history, repo, body.rules_hash)
            except (ValueError, RuntimeError):
                raise HTTPException(409, "Refresh and review the current candidate") from None
        return {"approved": True}

    @app.get("/api/costs", dependencies=[Depends(require)])
    def costs():
        with state.connect() as db:
            repos = {row[0] for row in db.execute("SELECT repo FROM repos")}
        amounts = []
        if repos and os.getenv("INGESTION_PROVIDER") == "bedrock":
            with history_for(repos) as history:
                for key in history.store.iter_keys("_runs/"):
                    if key.endswith(".json"):
                        record = json.loads(history.store.read(key))
                        cost = record.get("est_cost_usd")
                        if (
                            record.get("cost_basis") == "embedding_estimate"
                            and record.get("repos")
                            and set(record["repos"]) <= repos
                            and type(cost) in (float, int)
                            and math.isfinite(cost)
                            and cost >= 0
                        ):
                            amounts.append(cost)
        return {"estimated_usd": sum(amounts) if amounts else None}

    app.mount("/", StaticFiles(directory=Path(__file__).with_name("static"), html=True))
    return app


def main():
    uvicorn.run(
        create_app(),
        host=os.getenv("PORTAL_HOST", "127.0.0.1"),
        port=int(os.getenv("PORTAL_PORT", "8080")),
        workers=1,
        access_log=False,
    )
