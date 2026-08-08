Set shell = CreateObject("WScript.Shell")
root = Replace(WScript.ScriptFullName, WScript.ScriptName, "")
shell.CurrentDirectory = root
shell.Run "pythonw.exe """ & root & "run.py""", 0, False
