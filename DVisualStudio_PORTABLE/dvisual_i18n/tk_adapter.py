# SPDX-License-Identifier: GPL-3.0-or-later
"""Translate display properties only. Never alter control variables or collection item values."""
from __future__ import annotations
from functools import wraps
from . import tr,message

def install():
    import tkinter as tk
    if getattr(tk,"_DV_QT",False) or getattr(tk,"_DV_I18N",False):
        return
    from tkinter import ttk, messagebox, filedialog, simpledialog, colorchooser
    tk._DV_I18N=True
    # Keep original callback contracts. No monkey-patching of Tcl, engines or global Python installs.
    def translate_options(options, dialog=False):
        options=dict(options)
        for k in ("title","message","prompt") if dialog else ("text","label"):
            if k in options:options[k]=(message if k in ("message","text") else tr)(options[k])
        if dialog and "filetypes" in options:
            options["filetypes"]=[(tr(label),pattern) for label,pattern in options["filetypes"]]
        return options

    def widget(cls, label=False):
        original=cls.__init__
        configure=cls.configure
        def mirror(self,var):
            # Display-only proxy; original StringVar is untouched, even if a controller reads it.
            cleanup(self)
            if not isinstance(var,tk.Variable):return var
            proxy=tk.StringVar(master=self,value=message(var.get()))
            token=var.trace_add("write",lambda *_:proxy.set(message(var.get())))
            self._dv_i18n_mirror=var,token,proxy
            self.bind("<Destroy>",lambda event:cleanup(self) if event.widget is self else None,add="+")
            return proxy
        def cleanup(self):
            old=getattr(self,"_dv_i18n_mirror",None)
            if old:
                self._dv_i18n_mirror=None
                try:old[0].trace_remove("write",old[1])
                except tk.TclError:pass
        @wraps(original)
        def init(self,master=None,cnf=None,**kw):
            values=dict(cnf or {});values.update(kw)
            # Initial creation must finish before creating the mirror variable.
            rawvar=values.get("textvariable") if label else None
            original(self,master,**translate_options(values))
            if rawvar is not None and isinstance(rawvar,tk.Variable):
                configure(self,textvariable=mirror(self,rawvar))
        @wraps(configure)
        def config(self,cnf=None,**kw):
            if isinstance(cnf,str) or (cnf is None and not kw):
                return configure(self,cnf,**kw) if cnf is not None else configure(self,**kw)
            options=dict(cnf or {});options.update(kw)
            if label and "textvariable" in options:
                options["textvariable"]=mirror(self,options["textvariable"])
            return configure(self,**translate_options(options))
        cls.__init__=init
        cls.configure=cls.config=config
    for cls in (tk.Label,ttk.Label):widget(cls,True)
    for cls in (tk.Button,tk.Checkbutton,tk.Radiobutton,tk.LabelFrame,ttk.Button,ttk.Checkbutton,ttk.Radiobutton,ttk.LabelFrame):
        widget(cls)
    # Read-only choices have a separate display variable. The application receives
    # canonical strings, including values that are used as dictionary keys.
    base_combo=ttk.Combobox
    class LocalizedCombobox(base_combo):
        def __init__(self,master=None,**kw):
            self._dv_combo=kw.get("state")=="readonly"
            self._dv_raw=None
            self._dv_display=None
            self._dv_busy=False
            self._dv_to_display={}
            self._dv_to_raw={}
            if not self._dv_combo:
                super().__init__(master,**kw);return
            raw=kw.pop("textvariable",None)
            values=kw.pop("values",())
            super().__init__(master,**kw)
            self._dv_raw=raw if isinstance(raw,tk.Variable) else tk.StringVar(master=self,value="")
            self._dv_display=tk.StringVar(master=self)
            self._dv_set_values(values)
            super().configure(textvariable=self._dv_display)
            self._dv_raw_token=self._dv_raw.trace_add("write",self._dv_update_display)
            self._dv_display_token=self._dv_display.trace_add("write",self._dv_update_raw)
            self._dv_update_display()
            self.bind("<Destroy>",self._dv_cleanup,add="+")
        def _dv_set_values(self,values):
            values=tuple(map(str,values))
            labels=tuple(tr(x) for x in values)
            # Never collapse distinct values into an ambiguous selection.
            if len(set(labels))!=len(set(values)):labels=values
            self._dv_to_display=dict(zip(values,labels))
            self._dv_to_raw=dict(zip(labels,values))
            super().configure(values=labels)
        def _dv_update_display(self,*_):
            if self._dv_busy:return
            self._dv_busy=True
            try:
                raw=str(self._dv_raw.get())
                self._dv_display.set(self._dv_to_display.get(raw,raw))
            finally:self._dv_busy=False
        def _dv_update_raw(self,*_):
            if self._dv_busy:return
            self._dv_busy=True
            try:
                text=self._dv_display.get()
                value=self._dv_to_raw.get(text,text)
                if str(self._dv_raw.get())!=value:self._dv_raw.set(value)
            finally:self._dv_busy=False
            # A raw-variable user trace may have selected another value.
            self._dv_update_display()
        def _dv_cleanup(self,event):
            if event.widget is not self:return
            for var,token in ((self._dv_raw,self._dv_raw_token),(self._dv_display,self._dv_display_token)):
                try:var.trace_remove("write",token)
                except tk.TclError:pass
        def configure(self,cnf=None,**kw):
            if not getattr(self,"_dv_combo",False) or isinstance(cnf,str) or (cnf is None and not kw):
                return super().configure(cnf,**kw)
            options=dict(cnf or {});options.update(kw)
            if "textvariable" in options and self._dv_display is not None:
                # This is rare: preserve standard behavior for a replaced variable.
                self._dv_raw.trace_remove("write",self._dv_raw_token)
                self._dv_raw=options.pop("textvariable")
                self._dv_raw_token=self._dv_raw.trace_add("write",self._dv_update_display)
            if "values" in options:self._dv_set_values(options.pop("values"))
            result=super().configure(**options) if options else None
            self._dv_update_display()
            return result
        config=configure
        def get(self):
            return str(self._dv_raw.get()) if self._dv_combo else super().get()
        def set(self,value):
            if self._dv_combo:self._dv_raw.set(value)
            else:super().set(value)
        def cget(self,key):
            if self._dv_combo and key=="values":return tuple(self._dv_to_display)
            return super().cget(key)
        __getitem__=cget
    ttk.Combobox=LocalizedCombobox
    def options_method(cls,name,key="text"):
        old=getattr(cls,name)
        @wraps(old)
        def method(self,*args,**kw):
            if key in kw:kw[key]=message(kw[key]) if key=="text" else tr(kw[key])
            return old(self,*args,**kw)
        setattr(cls,name,method)
    for cls in (tk.Tk,tk.Toplevel):
        old=cls.title
        def title(self,string=None,_old=old):
            return _old(self) if string is None else _old(self,message(string))
        cls.title=cls.wm_title=title
    options_method(tk.Canvas,"create_text")
    options_method(tk.Canvas,"itemconfigure")
    tk.Canvas.itemconfig=tk.Canvas.itemconfigure
    options_method(ttk.Treeview,"heading")
    options_method(ttk.Notebook,"add")
    options_method(ttk.Notebook,"tab")
    for name in ("add_command","add_cascade","add_checkbutton","add_radiobutton","entryconfigure"):
        options_method(tk.Menu,name,"label")
    tk.Menu.entryconfig=tk.Menu.entryconfigure
    for mod,names in ((messagebox,("showinfo","showwarning","showerror","askquestion","askokcancel","askretrycancel","askyesno","askyesnocancel")),
                      (simpledialog,("askstring","askinteger","askfloat")),
                      (filedialog,("askopenfilename","askopenfilenames","asksaveasfilename","askdirectory","askopenfile","askopenfiles","asksaveasfile")),
                      (colorchooser,("askcolor",))):
        for name in names:
            old=getattr(mod,name,None)
            if old is None:continue
            def wrap(old,position):
                @wraps(old)
                def call(*args,**kw):
                    if position:
                        args=list(args)
                        for i in range(min(2,len(args))):args[i]=(tr if i==0 else message)(args[i])
                    return old(*args,**translate_options(kw,True))
                return call
            setattr(mod,name,wrap(old,mod in (messagebox,simpledialog)))
