# SPDX-License-Identifier: GPL-3.0-or-later
"""The update dialog uses the same Tk controls in the classic and Qt workspaces."""
from queue import Empty, Queue
from threading import Event, Thread
import tkinter as tk
from tkinter import messagebox

from desktop import internal_update
from .amateur import tr2


class UpdateAction:
    def __init__(self, workspace, root):
        self.workspace = workspace
        self.root = root
        self.busy = False
        self.cancel = None
        self.status = None

    def request_cancel(self):
        if self.busy and self.cancel is not None:
            self.cancel.set()
            if self.status is not None and self.status.winfo_exists():
                self.status.configure(text=tr2("Cancelando; espera a que termine la operación segura…",
                                               "Canceling; waiting for the safe operation to finish…"))

    def _ready(self, window):
        app = self.workspace
        open_windows = any(isinstance(child, tk.Toplevel) and child is not window
                           and child.winfo_exists() for child in app.root.winfo_children())
        if app.controller.active() or open_windows or getattr(getattr(app, "hub", None), "busy", False):
            messagebox.showinfo(
                tr2("Actualización interna", "Internal update"),
                tr2("Guarda y cierra los estudios y las demás ventanas antes de actualizar.",
                    "Save and close studios and other windows before updating."),
                parent=window,
            )
            return False
        return True

    def start(self, window, button, status):
        if self.busy or not self._ready(window):
            return
        title = tr2("Actualización interna", "Internal update")
        result = Queue()

        def launch(operation, state, callback):
            self.busy = True
            cancel = self.cancel = Event()
            self.status = status
            status.configure(text=state)
            button.configure(text=tr2("Cancelar", "Cancel"), command=self.request_cancel)

            def exit_settings():
                self.request_cancel()

            window.protocol("WM_DELETE_WINDOW", exit_settings)

            def worker():
                try:
                    result.put((operation(cancel), None))
                except Exception as error:
                    result.put((None, error))

            def poll():
                try:
                    value, error = result.get_nowait()
                except Empty:
                    self.workspace.root.after(100, poll)
                    return
                self.busy = False
                self.cancel = None
                self.status = None
                parent = window if window.winfo_exists() else self.workspace.root
                if window.winfo_exists():
                    window.protocol("WM_DELETE_WINDOW", window.destroy)
                if button.winfo_exists():
                    button.configure(state="normal", text=tr2("Buscar actualización", "Check for updates"),
                                     command=lambda: self.start(window, button, status))
                if isinstance(error, InterruptedError) and cancel.is_set():
                    if status.winfo_exists():
                        status.configure(text=tr2("Actualización cancelada.", "Update canceled."))
                    return
                if error:
                    short = tr2("No se pudo completar la actualización.", "Could not complete the update.")
                    if status.winfo_exists():
                        status.configure(text=short)
                    messagebox.showerror(title, short + "\n" + str(error)[:350], parent=parent)
                    return
                if cancel.is_set() and callback is checked:
                    if status.winfo_exists():status.configure(text=tr2("Actualización cancelada.", "Update canceled."))
                    return
                callback(value, parent)

            Thread(target=worker, daemon=True).start()
            self.workspace.root.after(100, poll)

        def installed(backup, parent):
            messagebox.showinfo(
                title,
                tr2("Archivos verificados e instalados. D’Visual se cerrará. Ábrelo de nuevo para usar la actualización.",
                    "Files verified and installed. D’Visual will close. Open it again to use the update."),
                parent=parent,
            )
            self.workspace.close()

        def checked(plan, parent):
            if not window.winfo_exists():
                return
            if not plan.entries and not plan.repair_inventory:
                status.configure(text=tr2("Tu copia está al día.", "Your copy is up to date."))
                return
            if not self._ready(window):
                status.configure(text="")
                return
            count = len(plan.entries)
            if count:
                prompt = tr2(
                    f"Versión interna {plan.version}. Se descargarán {count} archivos de la aplicación. Se guardará un respaldo de los archivos reemplazados. ¿Actualizar?",
                    f"Internal version {plan.version}. {count} application files will be downloaded. Replaced files will be backed up. Update?",
                )
            else:
                prompt = tr2("Los archivos están al día. ¿Actualizar el registro de integridad de esta instalación?",
                             "Files are up to date. Update this installation's integrity inventory?")
            if messagebox.askyesno(title, prompt, parent=parent):
                launch(lambda cancel: internal_update.apply(self.root, plan, cancel=cancel),
                       tr2("Descargando y verificando…", "Downloading and verifying…"), installed)
            else:
                status.configure(text="")

        launch(lambda cancel: internal_update.check(self.root, cancel=cancel),
               tr2("Buscando actualización…", "Checking for updates…"), checked)
