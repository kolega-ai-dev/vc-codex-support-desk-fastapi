# Schema Setup

This benchmark app uses SQLAlchemy metadata as the canonical schema source. Running `python -m app.seed` or importing `app.main` creates the local schema, and `python -m app.seed` resets and reseeds it for review.

The file is present so the repository has an explicit migrations/schema setup location; future schema changes can be converted into Alembic revisions here.
