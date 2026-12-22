Option Explicit
Dim sh, fso, base, ws, icon, sc, desk, old

Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
base = fso.GetParentFolderName(WScript.ScriptFullName)
ws = sh.ExpandEnvironmentStrings("%SystemRoot%") & "\System32\wscript.exe"
icon = base & "\assets\melora.ico"

Sub MakeLink(path)
    On Error Resume Next
    Set sc = sh.CreateShortcut(path)
    sc.TargetPath = ws
    sc.Arguments = Chr(34) & base & "\launch.vbs" & Chr(34)
    sc.WorkingDirectory = base
    sc.Description = "Melora music visualizer"
    sc.IconLocation = icon & ",0"
    sc.WindowStyle = 7
    sc.Save
    On Error GoTo 0
End Sub

MakeLink base & "\Melora.lnk"
desk = sh.SpecialFolders("Desktop")
If Len(desk) > 0 Then
    MakeLink desk & "\Melora.lnk"
    On Error Resume Next
    old = desk & "\Silk Contour.lnk"
    If fso.FileExists(old) Then fso.DeleteFile old, True
    On Error GoTo 0
End If
