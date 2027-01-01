"""Finds the plug-ins. A plug-in is one file in apps, writers, backdrops or videos. See PLUGINS.md."""
import importlib
import os
import re

from .data import SetupError


def load(kind, name):
    if not re.fullmatch(r"[a-z][a-z0-9_]*", name):
        raise SetupError(f"config.json: {name!r} is not a plug-in name.")
    try:
        return importlib.import_module(f"poster.{kind}.{name}")
    except ModuleNotFoundError as e:
        if e.name != f"poster.{kind}.{name}":
            raise
        raise SetupError(f"config.json names {name!r}, but there is no file poster/{kind}/{name}.py.") from None


def secrets(plugin):
    """The secrets that a plug-in asks for in SECRETS. "A|B" means that either one will do."""
    out = {}
    for wanted in getattr(plugin, "SECRETS", ()):
        names = wanted.split("|")
        value = next((v for n in names if (v := os.environ.get(n, "").strip())), "")
        if not value:
            raise SetupError(f"The secret {names[0]} is missing. Add it under Settings > Secrets and variables > Actions.")
        out[names[0]] = value
    return out


def apps_on(cfg):
    """The apps that are switched on, without Instagram's picture post, which leads the schedule."""
    return {name: app for name, app in cfg.get("apps", {}).items() if app.get("on") and name != "instagram"}


def video_first(cfg):
    """Whether the video goes out at the posting time and the pictures later, at "pictures_time"."""
    return bool(cfg.get("pictures_time")) and instagram_on(cfg) and "instagram_reel" in apps_on(cfg)


def instagram_on(cfg):
    return cfg.get("apps", {}).get("instagram", {}).get("on", True)
