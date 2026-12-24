# Configures Tracker’s local hosts, registered apps and PostgreSQL connection.

import os
from secrets import token_urlsafe


SECRET_KEY = os.environ.get("TRACKER_SECRET_KEY") or token_urlsafe(32)
ALLOWED_HOSTS = ["127.0.0.1", "localhost"]
ROOT_URLCONF = "tracker_config.urls"
INSTALLED_APPS = ["tracker"]
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("TRACKER_DB_NAME", "tracker_db"),
        "USER": os.environ.get("TRACKER_DB_USER", ""),
        "PASSWORD": os.environ.get("TRACKER_DB_PASSWORD", ""),
        "HOST": os.environ.get("TRACKER_DB_HOST", ""),
        "PORT": os.environ.get("TRACKER_DB_PORT", ""),
    },
}
