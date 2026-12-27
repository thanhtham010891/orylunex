"""An agent that works for a project without its PM having made it, as one an admin added before PMs formed their team:
with a name and a token of its own (tests are not a package: imported by name)."""

from orylunex.actors.models import Actor
from orylunex.actors.repository import ActorRepository
from orylunex.actors.service import _digest, free_public_id
from orylunex.core.db import Database
from orylunex.services import Services

TOKEN = "oryl_of-its-own"


def add_teammate(db: Database, services: Services, name: str, *projects: int) -> Actor:
    actors = ActorRepository(db)
    roles = dict.fromkeys(projects, "teammate")
    made = actors.add_agent(name, roles, free_public_id(actors), _digest(TOKEN + name), services.clock())
    with db.transaction() as conn:
        conn.execute("UPDATE actor_projects SET about = 'Works', model = 'sonnet' WHERE actor_id = ?", (made.id,))
    return services.actors.agent(made.public_id or "")
