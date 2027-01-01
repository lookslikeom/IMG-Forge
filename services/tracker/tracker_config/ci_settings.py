"""Isolated test settings; never point CI at a developer or production database."""

from tracker_config.settings import *  # noqa: F403

DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
USE_TZ = True
