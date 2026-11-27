"""Alembic environment for the workspace database. Invoked through nexo.storage.migrations."""

from alembic import context

from nexo.storage.workspace_models import WorkspaceBase as Base

target_metadata = Base.metadata

# Virtual tables (FTS5, vec0) and their shadow tables are managed with raw SQL.
EXCLUDED_PREFIXES = ("chunk_fts",)


def include_object(obj, name, type_, reflected, compare_to):
    return not (type_ == "table" and name.startswith(EXCLUDED_PREFIXES))


connection = context.config.attributes["connection"]
context.configure(
    connection=connection,
    target_metadata=target_metadata,
    render_as_batch=True,
    include_object=include_object,
)
with context.begin_transaction():
    context.run_migrations()
