"""Shared Linux GUI helper bootstrap for the modal plugin generators.

Builds the Blood pkg/ui helper (`modal_gui_linux.main`) and stages it next to the generated
plugin project so the Linux build script can link the Linux GUI shim and copy the helper +
raw RGBA hero image into dist/. Requires Blood, Clang, wgpu-native v29 headers/libs, and a
BLOOD_CC wrapper (or ~/.local/bin/wgpu-cc) that adds them (see pkg/ui/README.md).
"""
import os
import shutil
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)


def prepare_linux_gui(proj, hero_rgba_src, blood_bin):
    if not os.path.exists(hero_rgba_src):
        print(f"Linux GUI: missing raw hero image {hero_rgba_src}")
        return False
    env = os.environ.copy()
    if not env.get("BLOOD_CC"):
        cand = os.path.expanduser("~/.local/bin/wgpu-cc")
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            env["BLOOD_CC"] = cand
    out = os.path.join(proj, "gui_helper")
    cmd = [blood_bin, "build", "modal_gui_linux.main", "-o", out]
    r = subprocess.run(cmd, cwd=REPO, env=env, text=True,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if r.returncode != 0:
        tail = "\n".join(r.stdout.rstrip().splitlines()[-8:])
        print("Linux GUI: blood pkg/ui helper build failed; falling back to headless")
        if tail:
            print(tail)
        return False
    shutil.copyfile(hero_rgba_src, os.path.join(proj, "hero.rgba"))
    shutil.copyfile(os.path.join(HERE, "modal_gui_linux.c"), os.path.join(proj, "modal_gui_linux.c"))
    return True
