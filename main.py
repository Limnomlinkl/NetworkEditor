# -*- coding: utf-8 -*-
"""Точка входа. Работает и как .py, и как собранный .exe (PyInstaller)."""

import os
import sys
from PIL import Image

# Подавляем предупреждение о большом изображении
Image.MAX_IMAGE_PIXELS = None


def app_dir():
    """Папка программы: рядом с .exe при заморозке, рядом с .py при запуске из исходников."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def prepare_environment():
    directory = app_dir()
    if directory not in sys.path:
        sys.path.insert(0, directory)
    try:
        os.chdir(directory)
    except OSError:
        pass


def main():
    prepare_environment()
    import tkinter as tk
    from tkinter import messagebox
    from editor import NetworkEditor

    root = tk.Tk()
    try:
        app = NetworkEditor(root)
    except Exception as exc:
        messagebox.showerror("Ошибка запуска", f"{type(exc).__name__}: {exc}")
        raise
    root.mainloop()


if __name__ == "__main__":
    main()