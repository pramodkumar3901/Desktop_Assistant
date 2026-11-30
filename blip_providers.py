"""The AI services Blip can think with: Claude, ChatGPT (through Codex), Antigravity
and GitHub Copilot, each through its own command-line tool and your own sign-in.

Blip sends other people's words to these tools (copied emails, pictures of your
screen), and some of them can read files and run commands. So every one-off question
runs with as much of that switched off as the tool allows. `caveat` says what couldn't
be; the user sees it before switching.

To add a service, write a Provider subclass and put it in PROVIDERS."""

import json
import os
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

import blip_session

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
HISTORY_CHARS = 12000    # how much of an answers-only chat goes along with a message
CHAT_TIMEOUT = 300
ANSWERS_ONLY = (
    "You are chatting through Blip, a tiny desktop pet that shows your reply on a small "
    "card, so keep it short and plain: no headings or tables. You can only answer in "
    "words: you can't open files, run commands or change anything here. If asked to, "
    "say that tasks need Blip's AI service set to Claude."
)


class Provider:
    key = label = program = ""
    places = ()          # where the tool installs itself, if it isn't on PATH
    model = None         # None: whatever the tool uses by default
    pictures = False     # can be asked about a picture
    tasks = False        # chat can do tasks, asking you first
    caveat = ""          # shown before switching to it
    install = ""         # how to get it

    def find(self):
        found = shutil.which(self.program)
        if found:
            return found
        for place in self.places:
            path = Path(os.path.expandvars(os.path.expanduser(place)))
            if path.exists():
                return str(path)
        return None

    def command(self, exe, prompt, system, stdin, picture):
        """(arguments, text for standard input) for one question with no tools."""
        raise NotImplementedError

    def read(self, out, err, code):
        """The answer in the tool's output, or RuntimeError."""
        raise NotImplementedError

    def failure(self, out, err, code):
        detail = " ".join((err or out or "").split())[-300:]
        return RuntimeError(f"{self.program} failed (exit {code}): {detail}")

    def ask(self, prompt, system, stdin="", timeout=120, picture=None, started=None):
        """One question in words, one answer in words. `picture` is PNG bytes.
        `started(process)` hands over the process, so it can be stopped."""
        exe = self.find()
        if not exe:
            raise RuntimeError(f"the '{self.program}' command was not found")
        if picture is not None and not self.pictures:
            raise RuntimeError(f"{self.label} can't be asked about pictures here")
        # An empty folder of its own, so no project's files or instructions come along.
        with tempfile.TemporaryDirectory(prefix="blip-ask-",
                                         ignore_cleanup_errors=True) as folder:
            file = None
            if picture is not None:
                file = self.picture_file(folder, picture)
            args, text = self.command(exe, prompt, system, stdin, file or picture)
            proc = subprocess.Popen(
                args, cwd=folder, env=blip_session.clean_env(), text=True,
                encoding="utf-8", errors="replace",
                stdin=subprocess.PIPE if text is not None else subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NO_WINDOW)
            if started:
                started(proc)
            try:
                out, err = proc.communicate(text, timeout=timeout)
            except subprocess.TimeoutExpired:
                end_tree(proc)
                proc.communicate()
                raise RuntimeError(f"{self.label} took too long to answer")
        answer = self.read(out, err, proc.returncode).strip()
        if not answer:
            raise RuntimeError(f"{self.label}'s answer was empty")
        return answer

    def picture_file(self, folder, picture):
        return None  # the picture goes in with the question


def end_tree(proc):
    """End a tool and anything it started."""
    if proc is None or proc.poll() is not None:
        return
    try:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                       capture_output=True, timeout=10, creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        proc.kill()


def joined(system, prompt, stdin):
    """For tools with no separate system prompt: everything in one message."""
    parts = [system, prompt]
    if stdin:
        parts.append(stdin)
    return "\n\n".join(p for p in parts if p)


def json_lines(text):
    for line in text.splitlines():
        try:
            data = json.loads(line)
        except ValueError:
            continue
        if isinstance(data, dict):
            yield data


class Claude(Provider):
    key, label, program = "claude", "Claude", "claude"
    places = ("~/.local/bin/claude.exe",)
    model = blip_session.MODEL
    pictures = tasks = True
    install = "Install Claude Code and sign in."

    def command(self, exe, prompt, system, stdin, picture):
        args = [exe, "-p", "--system-prompt", system, "--model", self.model,
                "--effort", "low", "--safe-mode", "--tools", "", "--strict-mcp-config",
                "--no-session-persistence"]
        if picture is None:
            args[2:2] = [prompt]
            return args + ["--output-format", "json"], stdin or ""
        import base64  # a picture goes in on standard input, never to disk
        message = {"type": "user", "message": {"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                         "data": base64.b64encode(picture).decode("ascii")}},
            {"type": "text", "text": prompt}]}}
        return (args + ["--input-format", "stream-json", "--output-format",
                        "stream-json", "--verbose"], json.dumps(message) + "\n")

    def read(self, out, err, code):
        results = [d for d in json_lines(out) if d.get("type") == "result"
                   or "result" in d]
        if not results:
            raise self.failure(out, err, code)
        reply = results[-1]
        if code != 0 or reply.get("is_error"):
            raise RuntimeError(f"claude failed: {str(reply.get('result'))[:300]}")
        return str(reply.get("result") or "")


# Codex features that give it ways to act or look around. Each is turned off.
CODEX_OFF = ("shell_tool", "unified_exec", "apps", "plugins", "remote_plugin",
             "browser_use", "browser_use_external", "in_app_browser", "computer_use",
             "multi_agent", "hooks", "image_generation", "view_image", "goals",
             "tool_suggest", "skill_search", "code_mode_host", "workspace_dependencies",
             "shell_snapshot")


class Codex(Provider):
    key, label, program = "codex", "ChatGPT (Codex)", "codex"
    places = ("%LOCALAPPDATA%/Programs/OpenAI/Codex/bin/codex.exe",)
    pictures = True
    caveat = ("It runs with its tools and web search off. A screen picture is saved to a "
              "temporary file for the question, then deleted.")
    install = "Install the Codex CLI, then run: codex login"

    def picture_file(self, folder, picture):
        path = Path(folder) / "picture.png"  # deleted with the folder
        path.write_bytes(picture)
        return str(path)

    def command(self, exe, prompt, system, stdin, picture):
        args = [exe, "exec"]
        if picture:
            args += ["-i", picture]
        args += ["--skip-git-repo-check", "--ephemeral", "--ignore-user-config",
                 "--ignore-rules", "--sandbox", "read-only", "--color", "never", "--json",
                 "-c", 'approval_policy="never"', "-c", 'web_search="disabled"']
        if self.model:
            args += ["--model", self.model]
        for feature in CODEX_OFF:
            args += ["--disable", feature]
        return args + ["-"], joined(system, prompt, stdin)

    def read(self, out, err, code):
        answer, problem = "", ""
        for event in json_lines(out):
            item = event.get("item") or {}
            if event.get("type") == "item.completed" and item.get("type") == "agent_message":
                answer = str(item.get("text") or "")  # the last one is the answer
            elif event.get("type") in ("turn.failed", "error"):
                problem = str((event.get("error") or {}).get("message")
                              or event.get("message") or "")
        if code != 0 or problem or not answer:
            raise (RuntimeError(f"codex failed: {problem[:300]}") if problem
                   else self.failure(out, err, code))
        return answer


# Antigravity's own permission names. These rules are added for Blip's runs only.
AGY_DENY = ("command", "unsandboxed", "read_file", "write_file", "read_url",
            "execute_url", "mcp")
AGY_MAX_CHARS = 28000    # the question goes on the command line, which Windows limits


class Antigravity(Provider):
    key, label, program = "antigravity", "Antigravity", "agy"
    places = ("%LOCALAPPDATA%/Microsoft/WinGet/Links/agy.exe",)
    caveat = ("Blip blocks its file, command and web-page tools, but I couldn't block its "
              "web search, so text hidden in something you copy could make it search for "
              "that text. It keeps its own record of every question. No screen pictures.")
    install = "Install the Antigravity CLI (agy) and sign in."

    def command(self, exe, prompt, system, stdin, picture):
        text = joined(system, prompt, stdin)
        if len(text) > AGY_MAX_CHARS:
            raise RuntimeError("that's too long to send to Antigravity")
        rules = {"toolPermission": "request-review",
                 "permissions": {"allow": [], "deny": [f"{n}(*)" for n in AGY_DENY]}}
        args = [exe, "--output-format", "json", "--print-timeout", "280s",
                "--disable-slash-commands", "--settings", json.dumps(rules)]
        if self.model:
            args += ["--model", self.model]
        return args + ["-p=" + text], None

    def read(self, out, err, code):
        try:
            reply = json.loads(out[out.index("{"):])
        except ValueError:
            raise self.failure(out, err, code)
        if code != 0 or reply.get("status") != "SUCCESS":
            raise self.failure(out, err, code)
        return str(reply.get("response") or "")


class Copilot(Provider):
    key, label, program = "copilot", "GitHub Copilot", "copilot"
    caveat = ("This one hasn't been tested: I built it from GitHub's documentation. It's "
              "asked to use no tools, but I haven't checked that. No screen pictures.")
    install = "Install the GitHub Copilot CLI, then run: copilot login"

    def command(self, exe, prompt, system, stdin, picture):
        # Only the tools listed may be used, and no real tool is called "none". The
        # question goes in on standard input.
        args = [exe, "-s", "--no-ask-user", "--available-tools=none",
                "--deny-tool=shell,write"]
        if self.model:
            args.append(f"--model={self.model}")
        return args, joined(system, prompt, stdin)

    def read(self, out, err, code):
        if code != 0:
            raise self.failure(out, err, code)
        return out


PROVIDERS = {p.key: p for p in (Claude(), Codex(), Antigravity(), Copilot())}
DEFAULT = "claude"
_current = PROVIDERS[DEFAULT]


def current():
    return _current


def use(key):
    global _current
    _current = PROVIDERS.get(key, PROVIDERS[DEFAULT])
    return _current


def set_models(models):
    """Per-service model names from the settings file. Claude's comes from BLIP_MODEL."""
    if isinstance(models, dict):
        for key, name in models.items():
            if key in PROVIDERS and key != "claude" and isinstance(name, str):
                PROVIDERS[key].model = name.strip() or None


# --- chat for the services that can only answer --------------------------------

def chat_text(history, message):
    """The conversation so far (newest kept when it's long) and the new message."""
    lines, used = [], 0
    for who, text in reversed(history):
        used += len(text)
        if used > HISTORY_CHARS:
            break
        lines.append(f"{who}: {text}")
    if not lines:
        return message
    return ("Our conversation so far:\n" + "\n\n".join(reversed(lines))
            + f"\n\nThe new message:\n{message}")


class AnswerTurn:
    """One chat message to a service that can only answer. Reports back like
    blip_session.Turn, as (turn, kind, value). Blip keeps the history, in memory."""

    resume = False

    def __init__(self, provider, message, history, events, log, extra=""):
        self.provider, self.message, self.history = provider, message, history
        self.events, self.log, self.extra = events, log, extra
        self.proc = None
        self.stopped = False
        threading.Thread(target=self.run, daemon=True).start()

    def put(self, kind, value=None):
        self.events.put((self, kind, value))

    def started(self, proc):
        self.proc = proc
        if self.stopped:
            self.kill()

    def run(self):
        try:
            answer = self.provider.ask(
                chat_text(self.history, self.message), ANSWERS_ONLY + self.extra,
                timeout=CHAT_TIMEOUT, started=self.started)
        except Exception as error:
            if self.stopped:
                self.put("stopped")
            else:
                self.log.warning("chat turn failed", exc_info=True)
                self.put("error", str(error))
            return
        if self.stopped:
            self.put("stopped")
            return
        self.history += [("Me", self.message), ("You", answer)]
        self.put("reply", answer)

    def answer(self, request, allow):
        return False  # it never asks for permission

    def stop(self):
        self.stopped = True
        threading.Thread(target=self.kill, daemon=True).start()

    def kill(self):
        end_tree(self.proc)
