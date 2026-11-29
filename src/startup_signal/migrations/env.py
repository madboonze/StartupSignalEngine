from alembic import context

from startup_signal.db import make_engine
from startup_signal.models import Base


def run_migrations() -> None:
    if context.is_offline_mode():
        raise RuntimeError("Offline (--sql) migrations are not configured.")
    engine = make_engine(context.config.attributes.get("database_url"))
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata,
                          compare_type=True)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


run_migrations()
