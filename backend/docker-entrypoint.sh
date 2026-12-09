#!/usr/bin/env sh
set -e

# Migrate before serving. The app refuses to start against a stale schema, so
# without this the container would boot-loop after any model change.
#
# This is correct for a single API instance. With several replicas starting at
# once, move migrations to a separate job that runs to completion first —
# concurrent `alembic upgrade` against the same database is not something to
# rely on.
echo "Applying migrations..."
alembic upgrade head

echo "Starting: $*"
exec "$@"
