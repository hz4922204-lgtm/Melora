Option Explicit
Dim sh, fso, base, cmd, q, code, bat
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
base = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = base
q = Chr(34)
bat = ChrW(&H542F) & ChrW(&H52A8) & ".bat"
cmd = "cmd.exe /d /c " & q & q & base & "\" & bat & q & " --silent" & q
code = sh.Run(cmd, 0, True)
If code <> 0 Then
    MsgBox "Melora could not start." & vbCrLf & _
           "Run " & ChrW(&H542F) & ChrW(&H52A8) & ".bat in a terminal to see the error.", _
           vbCritical, "Melora"
End If
