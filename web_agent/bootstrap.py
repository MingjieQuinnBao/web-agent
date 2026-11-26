"""Composition root: the only place that wires services to concrete adapters."""

from dataclasses import dataclass, replace

from .application.chat import ChatService
from .application.sessions import SessionService
from .application.materials import MaterialsService
from .application.models import ModelCatalog
from .config import Settings
from .infrastructure.documents import DocumentLibrary
from .infrastructure.models import DeepSeekModel, LocalPreviewModel
from .infrastructure.runs import FileRuns
from .infrastructure.sessions import SQLiteSessions
from .infrastructure.notes import FileNotes
from .infrastructure.custom_skills import PersonalSkills
from .config import PROJECT_ROOT


@dataclass(frozen=True)
class Application:
    settings: Settings
    chat: ChatService
    sessions: SessionService
    runs: FileRuns
    model_name: str
    models: ModelCatalog
    skills: SkillCatalog


def create_application(settings: Settings, *, model=None, embedder=None, personal_skills=False) -> Application:
    sessions = SQLiteSessions(settings.data_dir / "sessions.sqlite3")
    documents = DocumentLibrary(settings.data_dir / "documents", embedder=embedder)
    runs = FileRuns(settings.data_dir / "runs")
    if model is not None:
        clients, default = {model.name: model}, model.name
    elif settings.api_key:
        clients = {name: DeepSeekModel(replace(settings, model=name))
                   for name in dict.fromkeys([settings.model, "deepseek-flash", "deepseek-v4-pro"])}
        default = settings.model
    else:
        model = LocalPreviewModel()
        clients, default = {model.name: model}, model.name
    catalog = ModelCatalog(clients, default)
    skills = PersonalSkills(PROJECT_ROOT / "skills", settings.data_dir / "skills" if personal_skills else None)
    materials = MaterialsService(documents, FileNotes(settings.data_dir / "notes"), settings.context_chars)
    from .application.tasks import TaskManager
    chat=ChatService(sessions, documents, catalog, materials, runs, settings.system_prompt, settings.context_chars, skills)
    chat.tasks=TaskManager(settings.data_dir/'tasks',chat)
    return Application(settings, chat, SessionService(sessions, documents, skills), runs, default, catalog, skills)
