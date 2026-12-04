"""Expose the cuDNN/cuBLAS DLLs shipped with torch to CTranslate2 (faster-whisper).

Must be imported BEFORE faster_whisper. On Windows, CTranslate2 looks for
cudnn64_9.dll / cublas64_12.dll on the DLL search path; the pip torch wheels
already bundle them under torch/lib and nvidia/*/bin.
"""
import os
import sys
import glob


def enable() -> list[str]:
    if sys.platform != "win32":
        return []
    added = []
    roots = []
    # nvidia-*-cu12 wheels come first: CTranslate2 links against CUDA 12, while
    # torch may ship CUDA 13 libs that would be picked up and fail to load.
    for site in sys.path:
        nvidia = os.path.join(site, "nvidia")
        if os.path.isdir(nvidia):
            roots.extend(sorted(glob.glob(os.path.join(nvidia, "*", "bin"))))
            roots.extend(sorted(glob.glob(os.path.join(nvidia, "*", "lib"))))
    try:
        import torch

        roots.append(os.path.join(os.path.dirname(torch.__file__), "lib"))
    except Exception:
        pass
    for path in roots:
        if os.path.isdir(path):
            try:
                os.add_dll_directory(path)
                added.append(path)
            except OSError:
                pass
    if added:
        os.environ["PATH"] = os.pathsep.join(added) + os.pathsep + os.environ.get("PATH", "")
    return added
