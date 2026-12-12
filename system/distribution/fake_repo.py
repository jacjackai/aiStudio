#!/usr/bin/env python3
"""安装器测试用的最小仓库夹具（#85 阶段 3b-2）。

薄壳靠 `$SRC/../../system/distribution/skillctl.py` 定位引擎，所以「改过的真源」
不能只拷技能目录：引擎、项目标记、分发规格、真源登记表一样都得跟着走，
否则测到的是薄壳那句「统一安装引擎不可用」，而不是安装行为本身。

本模块只做搬运与收窄——把 `packages.json` 裁到被测的那一个包——一件安装语义都不带。
语义仍然只有 `package_spec.py` 解析、`skillctl.py` 执行这一套。
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dep_closure   # noqa: E402  (同目录兄弟件：闭包清单只由解析器算，夹具不自己猜)
import package_spec  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
ENGINE_DIR = Path("system/distribution")
# 引擎运行需要的全部兄弟件：少一样，薄壳就会在「引擎不可用」那一步停下，测不到安装。
ENGINE_FILES = ("skillctl.py", "package_spec.py", "dep_closure.py", "clients.json")
MARKERS = ("AGENTS.md", "system/distribution/clients.json", "system/distribution/packages.json")

_HEAD = "import os, shutil\n_K = os.environ.get('KIT_TARGET', '')\n"
PATCH_BODIES = {
    # 等价于 3b-1 的假 `cp`：命令本身退 0，载荷项却没落到安装位。
    # 引擎在 copy 之后紧跟着 chmod，真会崩在文件系统错误上——所以这一注入同时让
    # 那条 chmod 容忍「目标不存在」，故障面与 bash 版一致（bash 里文件不在就没有那次 chmod）。
    "drop_copy": (
        _HEAD
        + "_copy = shutil.copy2\n"
          "_chmod = os.chmod\n"
          "def _skip(src, dst, **kw):\n"
          "    if _K and str(dst).endswith(_K):\n"
          "        return str(dst)\n"
          "    return _copy(src, dst, **kw)\n"
          "def _tolerant(path, mode, **kw):\n"
          "    try:\n"
          "        return _chmod(path, mode, **kw)\n"
          "    except FileNotFoundError:\n"
          "        if _K and str(path).endswith(_K):\n"
          "            return None\n"
          "        raise\n"
          "shutil.copy2 = _skip\n"
          "os.chmod = _tolerant\n"),
    "corrupt_copy": (
        _HEAD
        + "_orig = shutil.copy2\n"
          "def _copy2(src, dst, **kw):\n"
          "    r = _orig(src, dst, **kw)\n"
          "    if _K and str(dst).endswith(_K):\n"
          "        open(dst, 'wb').write(b'CORRUPTED-BY-TEST\\n')\n"
          "    return r\n"
          "shutil.copy2 = _copy2\n"),
    # copy2 内部的 copystat 也走 os.chmod，所以命中的那份文件无论谁调都被钉成 0600；
    # 用例只挑声明权限不是 0600 的文件当靶子，「设成功了」与「设错了」必然分得开。
    "wrong_chmod": (
        _HEAD
        + "_orig = os.chmod\n"
          "def _chmod(path, mode, **kw):\n"
          "    if _K and str(path).endswith(_K):\n"
          "        mode = 0o600\n"
          "    return _orig(path, mode, **kw)\n"
          "os.chmod = _chmod\n"),
}


def _carry_file(dest: Path, rel: str) -> None:
    src = REPO / rel
    if src.is_file():
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, target)


def _carry_closure(dest: Path, name: str) -> None:
    """把该包的依赖闭包按仓库内原路径搬进夹具。

    声明了 `dep_preflight` 的包会在写盘之前逐个 required 依赖验在位（`--closure` 还跑一遍
    传递闭包）——夹具里没有这些文件就停在预检上，测不到同步本身。搬哪几份由
    `dep_closure.resolve_closure` 算，夹具不另列一份名单，免得两处口径各自漂移。
    """
    skill = REPO / "system" / "skills" / name
    if not (skill / dep_closure.MANIFEST_NAME).is_file():
        return
    resources = dep_closure.resolve_closure(REPO, skill)["resources"]
    owners = {item["source"] for item in resources.values()} | {name}
    for item in resources.values():
        _carry_file(dest, item["source_path"])
    for owner in sorted(owners):
        _carry_file(dest, f"system/skills/{owner}/{dep_closure.MANIFEST_NAME}")


def build(dest: Path, name: str) -> Path:
    """在 dest 里搭一座只登记 `name` 一个包的仓库，返回仓库根。

    规格裁到单包是必要的：`package_spec.load()` 会逐条核对真源目录，
    留下别的包就等于要求夹具里也有别的包。
    """
    src_spec = json.loads((REPO / package_spec.SPEC_REL.as_posix()).read_text(encoding="utf-8"))
    if name not in src_spec["packages"]:
        raise AssertionError(f"{name} 未在 {package_spec.SPEC_REL.as_posix()} 登记，夹具无从构造")
    dest.mkdir(parents=True, exist_ok=True)
    for rel in ENGINE_FILES:
        target = dest / ENGINE_DIR / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / ENGINE_DIR / rel, target)
    for marker in MARKERS:
        target = dest / marker
        if not target.exists():
            target.write_text("# 夹具仓库标记（fake_repo.build 写入）\n", encoding="utf-8")
    spec = {"schema_version": src_spec["schema_version"],
            "packages": {name: copy.deepcopy(src_spec["packages"][name])}}
    spec_path = dest / package_spec.SPEC_REL.as_posix()
    spec_path.parent.mkdir(parents=True, exist_ok=True)
    spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    skill = dest / "system" / "skills" / name
    if skill.exists():
        raise AssertionError(f"夹具目录已存在，拒绝覆盖 → {skill}")
    shutil.copytree(REPO / "system" / "skills" / name, skill,
                    ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", ".DS_Store"))
    _carry_closure(dest, name)
    registry = dest / package_spec.TRUTH_REL.as_posix()
    if not registry.exists():      # 被测包不是 skill-edit-sync 时，登记表按仓库内的固定路径另搬一份
        registry.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / package_spec.TRUTH_REL.as_posix(), registry)
    return dest


def entry_of(root: Path, name: str) -> dict:
    """夹具里那份规格的归一化条目（含校验）——测试的期望集合一律从这里算。"""
    return package_spec.load(root)[name]


def payload_of(root: Path, name: str) -> list[str]:
    return package_spec.resolve_payload(entry_of(root, name), root / "system" / "skills" / name)


def modes_of(root: Path, name: str) -> dict[str, int]:
    entry = entry_of(root, name)
    skill = root / "system" / "skills" / name
    return {rel: package_spec.mode_for(entry, rel, skill) for rel in payload_of(root, name)}


def landing_paths(root: Path, name: str) -> list[tuple[str, str, str]]:
    """该包声明的落点：(id, HOME 相对路径, on_absent)，按规格里的顺序。"""
    return [(l["id"], l["path"], l["on_absent"]) for l in entry_of(root, name)["landings"]]


def write_registry(root: Path, name: str, *, truth: str | None = "keep",
                   personal: list[str] | None = None, runtime: list[str] | None = None) -> Path:
    """重写夹具里的真源登记表，只留被测这一包。

    保留规则（G6）与「没有 truth 行就拒绝」（G5）都由这张表驱动，反例必须能在夹具里
    造出来——仓库那份真源表不被测试改动。
    `truth=None` 表示不写 truth 行（G5 的反例）；其它字符串表示改指向。
    """
    path = root / package_spec.TRUTH_REL.as_posix()
    lines = [f"# 夹具登记表（fake_repo.write_registry 写入）· 包 {name}"]
    if truth is not None:
        lines.append(f"truth {name} {f'system/skills/{name}' if truth == 'keep' else truth}")
    else:
        lines.append(f"# 反例：{name} 的 truth 行被删除")
    for p in personal or []:
        lines.append(f"personal {name} {p}")
    for r in runtime or []:
        lines.append(f"runtime {name} {r}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def registry_rows(root: Path, name: str) -> dict:
    """夹具登记表里这一包三种行的读数（truth / personal / runtime）——期望集合按它算。"""
    return package_spec.registry_rows(root, name)


def spec_entry(root: Path, name: str) -> dict:
    """夹具里 `packages.json` 的原始条目（未归一化）——反例注入改的就是它。"""
    doc = json.loads((root / package_spec.SPEC_REL.as_posix()).read_text(encoding="utf-8"))
    return doc["packages"][name]


def write_spec(root: Path, name: str, entry: dict) -> Path:
    path = root / package_spec.SPEC_REL.as_posix()
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["packages"][name] = entry
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def install_script(root: Path, name: str) -> Path:
    return root / "system" / "skills" / name / "install.sh"


def run_shell(install_sh: Path, home: Path, extra: list[str] | None = None,
              env_extra: dict[str, str] | None = None) -> tuple[int, str]:
    """跑薄壳（等价于席上 `bash install.sh`），HOME 指向假安装位。"""
    env = dict(os.environ, HOME=str(home))
    env.update(env_extra or {})
    proc = subprocess.run(["bash", str(install_sh), *(extra or [])], env=env,
                          capture_output=True, text=True, errors="replace", timeout=300)
    out = proc.stdout + proc.stderr
    for bad in ("\ufffd", "unbound variable", "command not found"):
        if bad in out:
            raise AssertionError(f"薄壳输出含 shell 级报错或乱码（{bad}）：\n{out}")
    return proc.returncode, out


def engine_patch(root: Path, kind: str, target: str) -> dict[str, str]:
    """在引擎那个 python 进程里注入一次故障，返回该并回 `run_shell` 的环境变量。

    3b-1 的安装器会 exec `cp`／`chmod`／`rm`，故障能靠 PATH 上的假命令注入。
    薄壳化以后这些动作都发生在 skillctl 进程内（`shutil.copy2`／`os.chmod`），
    PATH 造假再也够不着——`sitecustomize` 由解释器启动时自动导入，拦的是同一批
    调用点，注入的故障与原来等价：漏件／字节被改坏／权限没设对。
    """
    if kind not in PATCH_BODIES:
        raise AssertionError(f"未定义的故障注入：{kind}")
    site = root / "_patch"
    site.mkdir(parents=True, exist_ok=True)
    (site / "sitecustomize.py").write_text(PATCH_BODIES[kind], encoding="utf-8")
    base = os.environ.get("PYTHONPATH")
    return {"PYTHONPATH": f"{site}{os.pathsep}{base}" if base else str(site),
            "KIT_TARGET": target}


def manifest(root: Path) -> dict[str, str]:
    """目录下全部文件的 相对路径 → SHA-256（拒绝路径用它证明「一个字节都没动」）。"""
    return {f.relative_to(root).as_posix(): hashlib.sha256(f.read_bytes()).hexdigest()
            for f in sorted(root.rglob("*")) if f.is_file()}
