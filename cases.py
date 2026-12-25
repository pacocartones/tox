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
 "INI reference": (ini("{[testenv:sra]install_command}"), RUN),
 "bang prefix in the source": (toml(src=L.replace('["python"', '["!", "python"')), CFG),
 "deps on a missing package, source pre": (toml(src=""), CFG),
 "empty argument kept": (toml(src=L.replace('"tail"', '"", "a b"')), RUN),
 "override, empty and blank arguments": (toml(src=L.replace('"tail"', '"", "a b"')), [*RUN, *X(R)]),
}
def run(item):
    name, (files, args) = item
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp).resolve()
        for p, t in files.items(): (root / p).write_text(t, encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if not k.startswith(("TOX", "PYTEST"))} | {"NO_COLOR": "1"}
        d = subprocess.run([sys.executable, "-m", "tox", *args], cwd=root, env=env, capture_output=True, text=True, encoding="utf-8", timeout=100)
    out = [l.strip().replace(str(root), "ROOT") for l in (d.stdout + "\n" + d.stderr).splitlines() if l.strip()]
    keep = [l for l in out if "install_deps>" in l or "rror" in l or "failed" in l] if args[0] == "run" else out
    return f"{name}\texit {d.returncode}: {re.sub(r'[0-9.]+ seconds', 'N seconds', ' | '.join((keep or out[-2:])[:6]))[:500]}"
with ThreadPoolExecutor(4) as pool:
    for line in pool.map(run, C.items()): print(line, flush=True)
