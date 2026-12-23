Option Explicit
Dim sh, fso, base, cmd, q, code, bat, app
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
base = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = base
q = Chr(34)
app = base & "\Melora.exe"
If fso.FileExists(app) Then
    code = sh.Run(q & app & q & " --gl", 1, True)
Else
    bat = ChrW(&H542F) & ChrW(&H52A8) & ".bat"
    cmd = "cmd.exe /d /c " & q & q & base & "\" & bat & q & " --silent" & q
    code = sh.Run(cmd, 0, True)
End If
If code <> 0 Then
    MsgBox "Melora could not start. OpenGL is required." & vbCrLf & _
           "Run Melora in a terminal or check the GPU driver.", _
           vbCritical, "Melora"
End If
