"""Opt-in PostgreSQL test database, isolated from deployment DB_* credentials."""
import os

from django.core.exceptions import ImproperlyConfigured

from .test_settings import *  # noqa: F403

if not os.environ.get("CI_POSTGRES_HOST"):
    raise ImproperlyConfigured("Set CI_POSTGRES_HOST to an isolated PostgreSQL test server.")

DATABASES = {"default": {
    "ENGINE": "django.db.backends.postgresql",
    "NAME": "nori_ci",
    "USER": os.environ.get("CI_POSTGRES_USER", "nori_ci"),
    "PASSWORD": os.environ.get("CI_POSTGRES_PASSWORD", ""),
    "HOST": os.environ["CI_POSTGRES_HOST"],
    "PORT": os.environ.get("CI_POSTGRES_PORT", "5432"),
    "CONN_MAX_AGE": 0,
    "OPTIONS": {"connect_timeout": 10},
    "TEST": {"NAME": "test_nori_ci"},
}}
