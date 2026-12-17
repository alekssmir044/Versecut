"""Opt-in macOS helper for local commits in one clone. Never pushes."""
import hashlib
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys


ROOT = Path.cwd().resolve()
GIT = ROOT/".git"
TOOLS = GIT/"versecut-tools"
SCANNER = TOOLS/"gitleaks"
SCRIPT = TOOLS/"autocommit.py"
HOOK = GIT/"hooks"/"pre-commit"
HOOK_TEXT = "#!/bin/sh\nexec /usr/bin/python3 -I .git/versecut-tools/autocommit.py check\n"
LABEL = "local.versecut.autocommit."+hashlib.sha256(os.fsencode(ROOT)).hexdigest()[:10]
PLIST = Path.home()/"Library"/"LaunchAgents"/(LABEL+".plist")
DOMAIN = "gui/"+str(os.getuid())
OPS = ("index.lock","HEAD.lock","MERGE_HEAD","CHERRY_PICK_HEAD","REVERT_HEAD",
       "REBASE_HEAD","rebase-apply","rebase-merge","sequencer","BISECT_START")
RULES = r"""
[extend]
useDefault = true
[[rules]]
id = "versecut-credential"
description = "Literal Jamendo ID or access credential"
regex = '''(?i)(?:client[ _-]?(?:id|secret)|access[ _-]?token|api[ _-]?key|password)["']?\s*[:=]\s*["'][^'"\r\n]{4,}["']'''
[[rules]]
id = "versecut-url"
description = "Private Versecut session link or Jamendo query"
regex = '''(?i)(?:127\.0\.0\.1:\d+/[a-z0-9_-]{24,}/|[?&]client_id=[a-z0-9_-]{4,})'''
"""


def git(*args):
    return subprocess.check_output(["/usr/bin/git", *args])


def check():
    names = git("diff","--cached","--name-only","--diff-filter=ACMRT","-z")
    if not names:
        return
    ignored = subprocess.run(["/usr/bin/git","check-ignore","--no-index","--stdin","-z"],
                             input=names,stdout=subprocess.DEVNULL)
    if ignored.returncode != 1:
        sys.exit("Проверьте индекс. Добавлен игнорируемый файл или не удалось прочитать правила.")
    subprocess.run([SCANNER,"git","--pre-commit","--staged","--no-banner","--redact=100",
                    "--config",TOOLS/"rules.toml","."],check=True)


def run():
    if any((GIT/op).exists() for op in OPS) or git("branch","--show-current").strip()!=b"main":
        return
    if not HOOK.exists() or HOOK.read_text()!=HOOK_TEXT or not os.access(HOOK,os.X_OK):
        sys.exit("Проверка перед коммитом отключена.")
    if subprocess.run(["/usr/bin/git","config","--get","core.hooksPath"],stdout=subprocess.DEVNULL).returncode!=1:
        sys.exit("Изменён каталог Git hooks.")
    state=git("status","--porcelain=v1","--untracked-files=no","-z").split(b"\0")[:-1]
    # Skip staged edits, deletions, type changes, unresolved conflicts and renames.
    if not state or any(not item.startswith(b" M ") for item in state):
        return
    files=[Path(os.fsdecode(item[3:])) for item in state]
    for file in files:
        if (file.is_symlink() or not file.is_file() or file.stat().st_size>2_000_000
                or file.parent.as_posix() not in (".","web","tests","scripts","docs")
                or file.suffix not in (".py",".js",".css",".html",".md",".command")):
            return
    git("commit","--only","-m","Autocommit Versecut updates","--",*(":(literal)"+str(f) for f in files))


def install():
    if not (ROOT/"versecut.py").exists() or not (GIT/"hooks").is_dir():
        sys.exit("Выполните установку из корня локального клона Versecut.")
    if HOOK.is_symlink() or (HOOK.exists() and HOOK.read_text()!=HOOK_TEXT):
        sys.exit("В проекте уже есть другой pre-commit hook.")
    if subprocess.run(["/usr/bin/git","config","--get","core.hooksPath"],stdout=subprocess.DEVNULL).returncode!=1:
        sys.exit("В проекте уже задан отдельный каталог Git hooks.")
    TOOLS.mkdir(exist_ok=True,mode=0o700)
    if not SCANNER.is_file():
        source=shutil.which("gitleaks")
        if not source:
            sys.exit("Для автокоммита установите Gitleaks 8.30.1.")
        shutil.copy2(source,SCANNER)
    subprocess.run([SCANNER,"version"],check=True)
    shutil.copyfile(__file__,SCRIPT)
    (TOOLS/"rules.toml").write_text(RULES)
    HOOK.write_text(HOOK_TEXT)
    HOOK.chmod(0o700)
    if PLIST.exists():
        stop()
    PLIST.parent.mkdir(parents=True,exist_ok=True)
    config=dict(Label=LABEL,ProgramArguments=["/usr/bin/python3","-I",str(SCRIPT),"run"],
                WorkingDirectory=str(ROOT),StartInterval=300,ProcessType="Background",
                StandardErrorPath=str(TOOLS/"autocommit.log"))
    PLIST.write_bytes(plistlib.dumps(config))
    subprocess.run(["launchctl","bootstrap",DOMAIN,PLIST],check=True)
    print(LABEL)


def stop():
    if PLIST.exists():
        if subprocess.run(["launchctl","print",DOMAIN+"/"+LABEL],capture_output=True).returncode==0:
            subprocess.run(["launchctl","bootout",DOMAIN+"/"+LABEL],check=True)
        PLIST.unlink()


if __name__=="__main__":
    actions={"install":install,"run":run,"check":check,"stop":stop}
    if len(sys.argv)!=2 or sys.argv[1] not in actions or not GIT.is_dir():
        sys.exit("Из корня клона Versecut запустите scripts/autocommit.py install|stop|run|check")
    actions[sys.argv[1]]()
