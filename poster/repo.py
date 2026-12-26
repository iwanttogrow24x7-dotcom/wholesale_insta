"""Saves files to the GitHub repository."""
import subprocess

from .data import ROOT


def git(*args):
    who = ["-c", "user.name=autoposter", "-c", "user.email=autoposter@users.noreply.github.com"]
    return subprocess.run(["git", *who, *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()


def push(message, path):
    """Commits one path and returns the commit id. Tries again if another run saved something first."""
    git("add", "-A", path)
    if git("diff", "--cached", "--name-only"):
        git("commit", "-m", message)
        for tries_left in (2, 1, 0):
            git("pull", "--rebase", "--autostash", "-q")
            try:
                git("push", "-q")
                break
            except subprocess.CalledProcessError:
                if not tries_left:
                    raise
    return git("rev-parse", "HEAD")
