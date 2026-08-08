Set fso = CreateObject("Scripting.FileSystemObject")
toolDir = fso.GetParentFolderName(WScript.ScriptFullName)
repoRoot = fso.GetParentFolderName(fso.GetParentFolderName(toolDir))
runPy = repoRoot & "\run.py"
Set shell = CreateObject("WScript.Shell")
shell.CurrentDirectory = repoRoot
shell.Run "pythonw.exe """ & runPy & """", 0, False
