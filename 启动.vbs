Option Explicit

Dim shell, fso, root, runPy, pythonw, localBase, progFiles, versions, v, folder

Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")

root = fso.GetParentFolderName(WScript.ScriptFullName)
runPy = root & "\run.py"
shell.CurrentDirectory = root

pythonw = FindPythonw()
If pythonw = "" Then
    MsgBox "未找到 Python。" & vbCrLf & vbCrLf & _
           "请安装 Python 3 并勾选 Add to PATH，" & vbCrLf & _
           "或双击 run.pyw / 启动(调试).bat 排查。", vbCritical, "号池测试工具"
    WScript.Quit 1
End If

shell.Run Quote(pythonw) & " " & Quote(runPy), 0, False

Function FindPythonw()
    Dim p, proc, line

    p = TryWhere("pythonw")
    If p <> "" And fso.FileExists(p) Then
        FindPythonw = p
        Exit Function
    End If

    localBase = shell.ExpandEnvironmentStrings("%LOCALAPPDATA%") & "\Programs\Python"
    progFiles = shell.ExpandEnvironmentStrings("%ProgramFiles%")
    versions = Array("313", "312", "311", "310", "39", "38")

    For Each v In versions
        p = localBase & "\Python" & v & "\pythonw.exe"
        If fso.FileExists(p) Then
            FindPythonw = p
            Exit Function
        End If
        p = progFiles & "\Python" & v & "\pythonw.exe"
        If fso.FileExists(p) Then
            FindPythonw = p
            Exit Function
        End If
    Next

    If fso.FolderExists(localBase) Then
        For Each folder In fso.GetFolder(localBase).SubFolders
            If Left(folder.Name, 6) = "Python" Then
                p = folder.Path & "\pythonw.exe"
                If fso.FileExists(p) Then
                    FindPythonw = p
                    Exit Function
                End If
            End If
        Next
    End If

    p = TryPyLauncherPythonw()
    If p <> "" And fso.FileExists(p) Then
        FindPythonw = p
        Exit Function
    End If

    FindPythonw = ""
End Function

Function TryWhere(cmd)
    On Error Resume Next
    Dim proc
    Set proc = shell.Exec("cmd /c where " & cmd)
    Do While proc.Status = 0
        WScript.Sleep 30
    Loop
    If proc.ExitCode = 0 Then
        TryWhere = Trim(proc.StdOut.ReadLine())
    Else
        TryWhere = ""
    End If
    On Error GoTo 0
End Function

Function TryPyLauncherPythonw()
    On Error Resume Next
    Dim proc, pyExe, pyDir
    Set proc = shell.Exec("py -3 -c ""import sys,os;print(os.path.join(os.path.dirname(sys.executable),'pythonw.exe'))""")
    Do While proc.Status = 0
        WScript.Sleep 30
    Loop
    If proc.ExitCode = 0 Then
        pyExe = Trim(proc.StdOut.ReadLine())
        If fso.FileExists(pyExe) Then
            TryPyLauncherPythonw = pyExe
            Exit Function
        End If
    End If
    TryPyLauncherPythonw = ""
    On Error GoTo 0
End Function

Function Quote(text)
    Quote = Chr(34) & text & Chr(34)
End Function
