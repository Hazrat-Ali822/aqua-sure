"""PostgreSQL 13 on a host that does not offer a newer version yet.

Django 5.2 refuses to connect below PostgreSQL 14. Nothing this project runs needs 14, so this
backend lowers only that version check. Django does not test the pair, and PostgreSQL 13 gets no
more security fixes: drop this package and DB_POSTGRESQL_13 once the host offers 14 or newer.
"""

from django.db.backends.postgresql import base, features


class DatabaseFeatures(features.DatabaseFeatures):
    minimum_database_version = (13,)


class DatabaseWrapper(base.DatabaseWrapper):
    features_class = DatabaseFeatures
