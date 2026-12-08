"""Show a small desktop hat until the owner wakes Dobby."""

import msvcrt
from pathlib import Path
import subprocess
import sys
import tkinter as tk
from tkinter import messagebox

ROOT = Path(__file__).resolve().parents[1]
TRANSPARENT = "#ff00ff"


def show_hat():
    window = tk.Tk()
    window.title("Dobby's Sorting Hat")
    window.overrideredirect(True)
    window.attributes("-topmost", True)
    window.attributes("-transparentcolor", TRANSPARENT)
    window.geometry(f"62x38+{window.winfo_screenwidth() - 100}+{window.winfo_screenheight() - 110}")

    hat = tk.Canvas(window, width=62, height=38, background=TRANSPARENT, highlightthickness=0)
    hat.pack()
    hat.create_polygon(
        11, 29, 21, 23, 22, 10, 32, 3, 45, 9, 49, 13, 36, 10, 42, 23, 49, 29,
        fill="#483057", smooth=True,
    )
    hat.create_rectangle(18, 25, 45, 30, fill="#b28a58", outline="")
    hat.create_oval(3, 29, 58, 37, fill="#35223e", outline="")

    def wait_for_sleep(process):
        result = process.poll()
        if result is None:
            window.after(500, wait_for_sleep, process)
            return
        window.deiconify()
        if result:
            messagebox.showerror("Dobby", f"Dobby stopped with exit code {result}.", parent=window)

    def wake(_event=None):
        try:
            process = subprocess.Popen(
                [sys.executable, "-B", str(ROOT / "app" / "desktop_chat.py"), "--open-chat"],
                cwd=ROOT,
            )
        except OSError as error:
            messagebox.showerror("Dobby", str(error), parent=window)
            return
        window.withdraw()
        wait_for_sleep(process)

    menu = tk.Menu(window, tearoff=False)
    menu.add_command(label="Wake Dobby", command=wake)
    menu.add_command(label="Hide until next sign-in", command=window.destroy)
    hat.bind("<Button-3>", wake)
    hat.bind("<Button-1>", lambda event: menu.tk_popup(event.x_root, event.y_root))
    window.mainloop()


if __name__ == "__main__":
    with (ROOT / ".startup-hat.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            sys.exit(0)
        show_hat()
