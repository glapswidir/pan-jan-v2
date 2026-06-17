"""FastAPI app: REST API + skill-manager UI.

Shares the live :class:`Assistant` so the "test console" exercises the exact same
routing the voice loop uses. New/edited skills are written to the first
configured skills directory and hot-reloaded by the registry.
"""

from __future__ import annotations

import keyword
import re
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
from starlette.requests import Request

from panjan.assistant import Assistant

TEMPLATES = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))

# Template for a brand-new skill created from the web UI.
SKILL_TEMPLATE = '''\
"""{description}"""

from __future__ import annotations

from panjan.skills.base import Skill, SkillContext, SkillResult


class {class_name}(Skill):
    name = "{name}"
    description = "{description}"
    examples = {examples!r}

    def can_handle(self, text: str) -> float:
        lowered = text.lower()
        return 1.0 if any(e.lower() in lowered for e in self.examples) else 0.0

    def handle(self, text: str, ctx: SkillContext) -> SkillResult:
        # TODO: implement your logic here.
        return SkillResult.speak("{reply}")
'''


class CreateSkill(BaseModel):
    name: str
    description: str = ""
    examples: list[str] = []
    reply: str = "To jest nowa umiejętność."


class SourceUpdate(BaseModel):
    source: str


class Ask(BaseModel):
    text: str


class Toggle(BaseModel):
    enabled: bool


def _slug(name: str) -> str:
    slug = re.sub(r"[^a-z0-9_]", "_", name.strip().lower()).strip("_")
    if not slug or slug[0].isdigit():
        slug = f"skill_{slug}"
    return slug


def _class_name(name: str) -> str:
    parts = re.split(r"[^a-zA-Z0-9]", name)
    cls = "".join(p.capitalize() for p in parts if p) or "Custom"
    return f"{cls}Skill"


def create_app(assistant: Assistant) -> FastAPI:
    app = FastAPI(title="Pan Jan")
    cfg = assistant.cfg
    registry = assistant.registry
    # Custom skills go in the first configured directory.
    custom_dir = Path(list(cfg.skills.dirs)[-1])
    custom_dir.mkdir(parents=True, exist_ok=True)

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request):
        return TEMPLATES.TemplateResponse(
            request, "index.html", {"assistant": cfg.assistant.name}
        )

    @app.get("/api/skills")
    def list_skills():
        registry.reload_if_changed()
        out = []
        for s in registry.all():
            src = registry.source_path(s.name)
            out.append({
                "name": s.name,
                "description": s.description,
                "examples": s.examples,
                "enabled": s.enabled,
                "editable": bool(src and custom_dir in src.parents),
                "file": src.name if src else None,
            })
        return {"skills": out}

    @app.post("/api/skills")
    def create_skill(body: CreateSkill):
        slug = _slug(body.name)
        if keyword.iskeyword(slug):
            slug = f"{slug}_skill"
        path = custom_dir / f"{slug}.py"
        if path.exists():
            raise HTTPException(409, f"A skill file '{path.name}' already exists.")
        code = SKILL_TEMPLATE.format(
            class_name=_class_name(body.name),
            name=slug,
            description=body.description or body.name,
            examples=body.examples,
            reply=body.reply.replace('"', "'"),
        )
        path.write_text(code, encoding="utf-8")
        registry.reload_if_changed()
        return {"ok": True, "file": path.name, "name": slug}

    @app.get("/api/skills/{name}/source")
    def get_source(name: str):
        path = registry.source_path(name)
        if not path:
            raise HTTPException(404, "Skill not found.")
        return {"name": name, "source": path.read_text(encoding="utf-8"),
                "editable": custom_dir in path.parents}

    @app.put("/api/skills/{name}/source")
    def put_source(name: str, body: SourceUpdate):
        path = registry.source_path(name)
        if not path:
            raise HTTPException(404, "Skill not found.")
        if custom_dir not in path.parents:
            raise HTTPException(403, "Built-in skills are read-only; copy to a custom skill.")
        # Compile first so a syntax error never breaks the running assistant.
        try:
            compile(body.source, str(path), "exec")
        except SyntaxError as exc:
            raise HTTPException(400, f"Syntax error: {exc}") from exc
        path.write_text(body.source, encoding="utf-8")
        registry.reload_if_changed()
        return {"ok": True}

    @app.post("/api/skills/{name}/toggle")
    def toggle(name: str, body: Toggle):
        if not registry.set_enabled(name, body.enabled):
            raise HTTPException(404, "Skill not found.")
        return {"ok": True, "enabled": body.enabled}

    @app.delete("/api/skills/{name}")
    def delete_skill(name: str):
        path = registry.source_path(name)
        if not path:
            raise HTTPException(404, "Skill not found.")
        if custom_dir not in path.parents:
            raise HTTPException(403, "Built-in skills cannot be deleted.")
        path.unlink()
        registry.reload_if_changed()
        return {"ok": True}

    @app.post("/api/ask")
    def ask(body: Ask):
        """Test console — same routing as the voice loop, no audio."""
        return {"reply": assistant.handle_text(body.text)}

    @app.get("/api/status")
    def status():
        llm_ok = bool(assistant.llm and assistant.llm.available())
        return {
            "assistant": cfg.assistant.name,
            "llm_enabled": cfg.llm.enabled,
            "llm_available": llm_ok,
            "llm_model": cfg.llm.model,
            "skill_count": len(registry.names),
        }

    return app
