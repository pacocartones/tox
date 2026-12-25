"""Print one line per tox configuration: the install command that tox runs."""
import json, os, pathlib, re, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor

ECHO = '["python", "-c", "import sys; print(sys.argv[1:])", "{opts}", "{packages}", "tail"]'
REF = '{ replace = "ref", env = "source", key = "install_command" }'
OVR = ["-x", "env.py.install_command={[env.source]install_command}"]


def toml(cmd=REF, src=ECHO, spre="false", pre="false", top="", extra=""):
    source = f"install_command = {src}\n" if src else ""
    own = f"install_command = {cmd}\n" if cmd else ""
    return {"tox.toml": f'skip_missing_interpreters = false\n{top}\n[env_run_base]\npackage = "skip"\n[env.source]\npip_pre = {spre}\n{source}'
            f'[env.py]\ndeps = ["six"]\npip_pre = {pre}\n{own}{extra}'}


RUN = ["run", "-r", "-e", "py", "--notest"]
CFG = ["config", "-e", "py", "-k", "install_command"]
CASES = {
    "own command, own pre": (toml(cmd=ECHO, pre="true"), RUN),
    "ref, no pre anywhere": (toml(), RUN),
    "ref, only the source has pre": (toml(spre="true"), RUN),
    "ref, only py has pre": (toml(pre="true"), RUN),
    "ref, both have pre": (toml(spre="true", pre="true"), RUN),
    "ref extend plus an argument, py pre": (toml(cmd=f'[{REF[:-2]}, extend = true }}, "more"]', pre="true"), RUN),
    "ref extend plus own opts": (toml(cmd=f'[{REF[:-2]}, extend = true }}, "more", "{{opts}}"]'), RUN),
    "ref extend plus own opts, py pre": (toml(cmd=f'[{REF[:-2]}, extend = true }}, "more", "{{opts}}"]', pre="true"), RUN),
    "ref extend plus own packages": (toml(cmd=f'[{REF[:-2]}, extend = true }}, "{{packages}}"]'), RUN),
    "two refs extended": (toml(cmd=f'[{REF[:-2]}, extend = true }}, {REF[:-2]}, extend = true }}]'), RUN),
    "ref of extend plus own opts": (toml(cmd='[{ replace = "ref", of = ["env", "source", "install_command"], extend = true }, "{opts}"]'), RUN),
    "own command with opts twice": (toml(cmd=ECHO.replace('"tail"', '"tail", "{opts}"')), RUN),
    "own command with a literal and a slot": (toml(cmd=ECHO.replace('"tail"', '{ replace = "env", name = "OPT" }')), RUN),
    "tox.ini opts twice": ({"tox.ini": "[testenv]\npackage=skip\n[testenv:py]\ndeps=six\ninstall_command=python -c 'import sys; print(sys.argv[1:])' {opts} {packages} tail {opts}\n"}, RUN),
    "tox-uv, ref extend plus own opts": (toml(cmd=f'[{REF[:-2]}, extend = true }}, "{{opts}}"]'), RUN),
    "override ref inside quotes, no packages slot": (toml(src='["echo", "{opts}"]'), [*CFG, "-x", 'env.py.install_command=sh -c "{[env.source]install_command}"']),
    "override ref inside quotes": (toml(), [*CFG, "-x", 'env.py.install_command=sh -c "{[env.source]install_command}"']),
    "override ref plus own opts": (toml(), [*RUN, OVR[0], OVR[1] + " {opts}"]),
    "ref, source without opts slot": (toml(src=ECHO.replace('"{opts}", ', "")), RUN),
    "ref, source without opts slot, py pre": (toml(src=ECHO.replace('"{opts}", ', ""), pre="true"), RUN),
    "ref, dashdash before packages, py pre": (toml(src=ECHO.replace('"{packages}"', '"--", "{packages}"'), pre="true"), RUN),
    "ref to the default command (config)": (toml(src=""), CFG),
    "ref to the default command, source pre (config)": (toml(src="", spre="true"), CFG),
    "ref to the default command, py pre (config)": (toml(src="", pre="true"), CFG),
    "ref of": (toml(cmd='{ replace = "ref", of = ["env", "source", "install_command"] }', spre="true"), RUN),
    "ref inside if, source pre": (toml(cmd=f'{{ replace = "if", condition = "factor.py", then = {REF}, else = ["x"] }}', spre="true"), RUN),
    "ref through a middle env, source pre": (toml(cmd=REF.replace("source", "mid"), spre="true", extra=f"[env.mid]\ninstall_command = {REF}\n"), RUN),
    "ref, literal slot text from the host": (toml(src=ECHO.replace('"{opts}"', '{ replace = "env", name = "OPT" }, "{opts}"')), RUN),
    "ref, source ignores the exit code": (toml(src=ECHO.replace('["python"', '["-", "python"')), RUN),
    "ref, source names its env_name": (toml(src=ECHO.replace('"tail"', '"{env_name}"')), RUN),
    "ref, source overridden on the command line": (toml(), [*RUN, "-x", "env.source.install_command=python -c 'import sys; print(sys.argv[1:])' {opts} {packages} cli"]),
    "ref to an undefined env (config)": (toml(cmd=REF.replace("source", "nope")), CFG),
    "circular ref (config)": (toml(src=REF.replace("source", "py")), CFG),
    "source is pep-723, no script (config)": (toml(src="", extra="").__class__({"tox.toml": toml(src="")["tox.toml"].replace("[env.source]\n", '[env.source]\nrunner = "virtualenv-pep-723"\n')}), CFG),
    "commands copy the install command, source pre": (toml(cmd="", spre="true", extra='commands = [{ replace = "ref", env = "source", key = "install_command" }]\n'), ["config", "-e", "py", "-k", "commands"]),
    "commands override copies it, source pre": (toml(cmd="", spre="true"), ["config", "-e", "py", "-k", "commands", "-x", "env.py.commands={[env.source]install_command}"]),
    "string reference inside a list (config)": (toml(cmd='["echo", "{[env.source]install_command}"]'), CFG),
    "override ref": (toml(), [*RUN, *OVR]),
    "override ref, source pre": (toml(spre="true"), [*RUN, *OVR]),
    "override ref, py pre": (toml(pre="true"), [*RUN, *OVR]),
    "override ref, literal slot text from the host": (toml(src=ECHO.replace('"{opts}"', '{ replace = "env", name = "OPT" }, "{opts}"')), [*RUN, *OVR]),
    "override ref plus an argument": (toml(), [*RUN, OVR[0], OVR[1] + " more"]),
    "override ref to the default command (config)": (toml(src=""), [*CFG, *OVR]),
    "override ref to a base table": (toml(extra=""), [*RUN, "-x", "env.py.install_command={[env_run_base]install_command}"]),
    "override with TOX_OVERRIDE": (toml(), [*RUN]),
    "pyproject.toml ref, py pre": ({"pyproject.toml": re.sub(r"^\[", "[tool.tox.", toml(pre="true")["tox.toml"].replace("skip_missing_interpreters = false\n", "[tool.tox]\n", 1).replace("[tool.tox]", "@@"), flags=re.M).replace("@@", "[tool.tox]")}, RUN),
    "tox.ini generated reference, py pre": ({"tox.ini": "[testenv]\npackage=skip\n[testenv:sr{a,b}]\ninstall_command=python -c 'import sys; print(sys.argv[1:])' {opts} {packages} tail\n[testenv:py]\ndeps=six\npip_pre=true\ninstall_command={[testenv:sra]install_command}\n"}, RUN),
    "tox-uv, ref, py pre": (toml(pre="true"), RUN),
    "tox-uv, ref to its default command (config)": (toml(src=""), CFG),
    "tox-uv, ref to its default command": (toml(src=""), RUN),
    "tox-uv, ref to its default command, source pre": (toml(src="", spre="true"), RUN),
    "tox-uv, ref to its default command, py pre": (toml(src="", pre="true"), RUN),
    "tox-uv, override ref to its default command": (toml(src=""), [*RUN, *OVR]),
    "tox-uv, tox.ini ref to its default command": ({"tox.ini": "[testenv]\npackage=skip\n[testenv:sr{a,b}]\npip_pre=false\n[testenv:py]\ndeps=six\ninstall_command={[testenv:sra]install_command}\n"}, RUN),
    "tox-uv, tox.ini ref to its default command, source pre": ({"tox.ini": "[testenv]\npackage=skip\n[testenv:sr{a,b}]\npip_pre=true\n[testenv:py]\ndeps=six\ninstall_command={[testenv:sra]install_command}\n"}, RUN),
}


def run(item):
    name, (files, args) = item
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp).resolve()
        for path, text in files.items():
            if name == "override ref to a base table":
                text = text.replace("[env_run_base]\n", f"[env_run_base]\ninstall_command = {ECHO}\n")
            (root / path).write_text(text, encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if not k.startswith(("TOX", "PYTEST"))}
        env.update(OPT="{opts}", NO_COLOR="1", COLUMNS="400")
        if name == "override with TOX_OVERRIDE":
            env["TOX_OVERRIDE"] = OVR[1]
        if name.startswith("tox-uv"):
            env["PYTHONPATH"] = UV
        done = subprocess.run([sys.executable, "-m", "tox", *args], cwd=root, env=env, capture_output=True, text=True, encoding="utf-8")
        out = (done.stdout + "\n" + done.stderr).replace(str(root), "ROOT").replace(UV, "UV")
    lines = [l.strip() for l in out.splitlines() if l.strip()]
    keep = [l for l in lines if "install_deps>" in l or l.startswith(("install_command", "commands", "['", "error", "ERROR")) or "failed" in l.lower() or "Error" in l]
    if args[0] == "config":
        keep = lines[1:] if done.returncode == 0 else keep or lines[-2:]
    text = " | ".join((keep or lines[-2:])[:4])
    return f"{name}\texit {done.returncode}: {re.sub(r'[0-9.]+ seconds', 'N seconds', text)[:420]}"


with tempfile.TemporaryDirectory() as UV:
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--no-deps", "--target", UV, "tox-uv", "tox-uv-bare", "uv"], check=False)
    with ThreadPoolExecutor(4) as pool:
        for line in pool.map(run, CASES.items()):
            print(line, flush=True)


import os, pathlib, re, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
S = "import sys; print(sys.argv[1:])"
L = f'["python", "-c", "{S}", "{{opts}}", "{{packages}}", "tail"]'
I = f"python -c '{S}' {{opts}} {{packages}} tail"
REF = '{ replace = "ref", env = "source", key = "install_command" }'
def toml(own=REF, src=L, spre="true", pre="false", base="", extra=""):
    o = f"install_command = {own}\n" if own else ""
    s = f"install_command = {src}\n" if src else ""
    return {"tox.toml": f'[env_run_base]\npackage = "skip"\n{base}[env.source]\ndeps = ["six"]\npip_pre = {spre}\n{s}[env.py]\ndeps = ["six"]\npip_pre = {pre}\n{o}{extra}'}
def ini(own, extra=""):
    return {"tox.ini": f"[testenv]\npackage=skip\n[testenv:sr{{a,b}}]\ninstall_command={I}\n[testenv:py]\ndeps=six\npip_pre=true\ninstall_command={own}\n{extra}"}
PLUG = """
from tox.plugin import impl
from tox.config.types import Command, InstallCommand, InstallPlaceholder as P
from tox.config.loader.memory import MemoryLoader
from tox.tox_env.python.pip.pip_install import Pip
from tox.tox_env.python.virtual_env.runner import VirtualEnvRunner
A = ["python", "-c", "import sys; print(sys.argv[1:])"]
class PlainPip(Pip):
    def default_install_command(self, conf, env_name):
        return Command([*A, *SLOTS])
class TextPip(Pip):
    def _register_config(self):
        self._env.conf.add_config("install_command", of_type=str, default="python -c 'import sys; print(sys.argv[1:])' text", desc="x")
class PostPip(Pip):
    def post_process_install_command(self, cmd):
        cmd = super().post_process_install_command(cmd)
        cmd.args.append("--plugin")
        return cmd
class ListPip(Pip):
    def _register_config(self):
        self._env.conf.add_config("install_command", of_type=list[str], default=[*A, "list"], desc="x", post_process=lambda args: [*args, "tail"])
def runner(name, pip):
    class R(VirtualEnvRunner):
        @property
        def installer(self):
            if self._installer is None:
                self._installer = pip(self)
            return self._installer
        @staticmethod
        def id():
            return name
    return R
@impl
def tox_register_tox_env(register):
    register.add_run_env(runner("plain", PlainPip))
    register.add_run_env(runner("text", TextPip))
    register.add_run_env(runner("post", PostPip))
    register.add_run_env(runner("list", ListPip))
@impl
def tox_add_env_config(env_conf, state):
    if MEMORY and env_conf.env_name == "source":
        env_conf.loaders.insert(0, MemoryLoader(install_command=InstallCommand([*A, P("{opts}"), P("{packages}"), "mem"])))
    if EDIT and env_conf.env_name == "source":
        env_conf["install_command"].args.append("--edited")
"""
def plug(slots="[]", memory=False, runner="", own=REF, spre="true", pre="false", src="", edit=False):
    f = toml(own=own, src=src, spre=spre, pre=pre)
    if runner: f["tox.toml"] = f["tox.toml"].replace("[env.source]\n", f'[env.source]\nrunner = "{runner}"\n')
    return f | {"toxfile.py": PLUG.replace("SLOTS", slots).replace("MEMORY", str(memory)).replace("EDIT", str(edit))}
O, OP = "['{opts}', 'tail']", "['{opts}', '{packages}', 'tail']"
MIX = "['{opts}', P('{packages}'), 'tail']"
RUN = ["run", "-r", "-e", "py", "--notest"]
CFG = ["config", "-e", "py", "-k", "install_command"]
X = lambda v: ["-x", f"env.py.install_command={v}"]
R = "{[env.source]install_command}"
C = {
 "both envs shown, source first": (toml(), ["config", "-e", "source,py", "-k", "install_command"]),
 "both envs shown, py first": (toml(), ["config", "-e", "py,source", "-k", "install_command"]),
 "both envs installed in one run": (toml(), ["run", "-r", "-e", "py,source", "--notest"]),
 "pip_pre on env_run_base": (toml(spre="true", pre="true", base="pip_pre = true\n"), RUN),
 "env_run_base holds the reference": (toml(own="", base=f"install_command = {REF}\n"), RUN),
 "override on env_run_base": (toml(own=""), [*RUN, "-x", f"env_run_base.install_command={R}"]),
 "package env copies": (toml(extra=f'[env.".pkg"]\ninstall_command = {REF}\n'), ["config", "-e", ".pkg", "-k", "install_command"]),
 "override with an unused default": (toml(), [*RUN, *X("{[env.source]install_command:pip install}")]),
 "override, missing env and a default": (toml(), [*CFG, *X("{[env.nope]nokey:python -m pip install {opts} {packages}}")]),
 "override names its own env": (toml(), [*CFG, *X("{[env.py]install_command} more")]),
 "override, dash before the reference": (toml(), [*RUN, *X("- " + R)]),
 "override, quoted, source without packages": (toml(src='["pip", "install", "{opts}"]', spre="false"), [*CFG, *X(f"sh -c '{R} \"$@\"' x")]),
 "override, quoted, source without packages, source pre": (toml(src='["pip", "install", "{opts}"]'), [*CFG, *X(f"sh -c '{R} \"$@\"' x")]),
 "INI, quoted, source without packages": ({"tox.ini": "[testenv]\npackage=skip\n[testenv:sr{a,b}]\ninstall_command=pip install {opts}\n[testenv:py]\ninstall_command=sh -c \"{[testenv:sra]install_command}\"\n"}, CFG),
 "slot inside a larger argument": (toml(src=L.replace('"tail"', '"--x={opts}"')), RUN),
 "description names the command": (toml(own="", extra=f'description = "{R}"\n'), ["config", "-e", "py", "-k", "description"]),
 "list_dependencies_command copies": (toml(own="", extra='list_dependencies_command = ' + REF + "\n"), ["config", "-e", "py", "-k", "list_dependencies_command"]),
 "set_env names the command": (toml(own="", extra=f'set_env.A = "{R}"\n'), ["config", "-e", "py", "-k", "set_env"]),
 "own packages twice": (toml(own=L.replace('"tail"', '"tail", "{packages}"')), RUN),
 "INI packages twice": (ini(I + " {packages}"), RUN),
 "INI reference plus own slots": (ini("{[testenv:sra]install_command} {opts} {packages}"), RUN),
 "INI, the command on two lines": (ini(I + "\n  " + I), RUN),
 "override, source without packages": (toml(src=L.replace('"{packages}", ', "")), [*RUN, *X(R)]),
 "override, source without packages, py pre": (toml(src=L.replace('"{packages}", ', ""), spre="false", pre="true"), [*RUN, *X(R)]),
 "INI reference": (ini("{[testenv:sra]install_command}"), RUN),
 "bang prefix in the source": (toml(src=L.replace('["python"', '["!", "python"')), CFG),
 "deps on a missing package, source pre": (toml(src=""), CFG),
 "empty argument kept": (toml(src=L.replace('"tail"', '"", "a b"')), RUN),
 "plugin default, plain opts, no packages, ref": (plug(O, runner="plain"), RUN),
 "plugin default, plain opts, no packages, ref, py pre": (plug(O, runner="plain", spre="false", pre="true"), RUN),
 "plugin default, plain opts, no packages, override": (plug(O, runner="plain"), [*RUN, *X(R)]),
 "plugin default, plain opts, no packages, quoted override": (plug(O, runner="plain"), [*CFG, *X(f"sh -c '{R}'")]),
 "plugin default, plain opts, typed packages, ref": (plug(MIX, runner="plain"), RUN),
 "plugin default, both plain, ref": (plug(OP, runner="plain"), RUN),
 "plugin default, both plain, override": (plug(OP, runner="plain"), [*RUN, *X(R)]),
 "plugin text command, ref": (plug(runner="text"), CFG),
 "plugin text command, override": (plug(runner="text"), [*RUN, *X(R)]),
 "plugin command in memory, ref, py alone": (plug(memory=True), RUN),
 "plugin command in memory, ref, source first": (plug(memory=True), ["config", "-e", "source,py", "-k", "install_command"]),
 "plugin command in memory, ref, py first": (plug(memory=True), ["config", "-e", "py,source", "-k", "install_command"]),
 "plugin command in memory, override": (plug(memory=True), [*RUN, *X(R)]),
 "plugin options in the post-process, source alone": (plug(runner="post", src=L), ["run", "-r", "-e", "source", "--notest"]),
 "plugin options in the post-process, ref": (plug(runner="post", src=L), RUN),
 "plugin options in the post-process, override": (plug(runner="post", src=L), [*RUN, *X(R)]),
 "plugin options in the post-process, default command, ref (config)": (plug(runner="post"), CFG),
 "plugin edits the loaded command, source alone": (plug(edit=True, src=L), ["run", "-r", "-e", "source", "--notest"]),
 "plugin edits the loaded command, ref": (plug(edit=True, src=L), RUN),
 "plugin edits the loaded command, override": (plug(edit=True, src=L), [*RUN, *X(R)]),
 "plugin edits the loaded command, default command, ref (config)": (plug(edit=True), CFG),
 "plugin list command with a post-process, ref": (plug(runner="list"), RUN),
 "plugin list command with a post-process, override": (plug(runner="list", own=""), [*RUN, *X(R)]),
 "plugin text command, override, no command of its own": (plug(runner="text", own=""), [*RUN, *X(R)]),
 "literal packages, quoted override": (toml(src="""["mytool", "{opts}", '\\{packages\\}']"""), [*CFG, *X(f"sh -c '{R}'")]),
 "literal packages, quoted override, no pre": (toml(src="""["mytool", "{opts}", '\\{packages\\}']""", spre="false"), [*CFG, *X(f"sh -c '{R}'")]),
 "literal packages from the host, quoted override": (toml(src='["mytool", "{opts}", { replace = "env", name = "PKG" }]'), [*CFG, *X(f"sh -c '{R}'")]),
 "literal packages, plain override": (toml(src=L.replace('"{packages}"', "'\\{packages\\}'")), [*RUN, *X(R)]),
 "literal packages, ref": (toml(src=L.replace('"{packages}"', "'\\{packages\\}'")), RUN),
 "literal packages and a slot, plain override": (toml(src=L.replace('"tail"', "'\\{packages\\}'")), [*RUN, *X(R)]),
 "override, empty and blank arguments": (toml(src=L.replace('"tail"', '"", "a b"')), [*RUN, *X(R)]),
}
def run(item):
    name, (files, args) = item
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp).resolve()
        for p, t in files.items(): (root / p).write_text(t, encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if not k.startswith(("TOX", "PYTEST"))} | {"NO_COLOR": "1", "PKG": "{packages}"}
        d = subprocess.run([sys.executable, "-m", "tox", *args], cwd=root, env=env, capture_output=True, text=True, encoding="utf-8", timeout=100)
    out = [re.sub(r'HASHSEED=\d+', 'HASHSEED=N', l.strip()).replace(str(root), "ROOT") for l in (d.stdout + "\n" + d.stderr).splitlines() if l.strip()]
    keep = [l for l in out if "install_deps>" in l or "rror" in l or "failed" in l] if args[0] == "run" else out
    return f"{name}\texit {d.returncode}: {re.sub(r'[0-9.]+ seconds', 'N seconds', ' | '.join((keep or out[-2:])[:6]))[:500]}"
with ThreadPoolExecutor(4) as pool:
    for line in pool.map(run, C.items()): print(line, flush=True)
