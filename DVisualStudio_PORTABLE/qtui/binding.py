"""Qt6 for release, Qt5 compatibility to run the portable Linux checks."""
try:
    from PySide6 import QtCore,QtGui,QtWidgets
    BINDING="PySide6"
except ImportError:
    if __import__('os').name=="nt":raise
    from PySide2 import QtCore,QtGui,QtWidgets
    BINDING="PySide2"
C,G,W=QtCore,QtGui,QtWidgets
Qt=C.Qt
def exec_dialog(d):
    return (getattr(d,"exec",None) or d.exec_)()
