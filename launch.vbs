' PromptForge 启动器
' 双击后：若服务没在跑就静默启动，然后打开独立应用窗口。再次双击只会再开一个窗口。
Option Explicit

Dim fso, sh, base, pyw, candidates, i, found

Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")

base = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = base

found = ""
candidates = Array( _
  sh.ExpandEnvironmentStrings("%LocalAppData%\Programs\Python\Python314\pythonw.exe"), _
  sh.ExpandEnvironmentStrings("%LocalAppData%\Programs\Python\Python313\pythonw.exe"), _
  sh.ExpandEnvironmentStrings("%LocalAppData%\Programs\Python\Python312\pythonw.exe"), _
  sh.ExpandEnvironmentStrings("%LocalAppData%\Programs\Python\Python311\pythonw.exe"), _
  sh.ExpandEnvironmentStrings("%ProgramFiles%\Python314\pythonw.exe"), _
  sh.ExpandEnvironmentStrings("%ProgramFiles%\Python313\pythonw.exe") _
)

For i = 0 To UBound(candidates)
  If fso.FileExists(candidates(i)) Then
    found = candidates(i)
    Exit For
  End If
Next

If found = "" Then
  On Error Resume Next
  found = sh.ExpandEnvironmentStrings("%LocalAppData%\Microsoft\WindowsApps\pythonw.exe")
  If Not fso.FileExists(found) Then found = "pythonw.exe"
  On Error GoTo 0
End If

sh.Run """" & found & """ """ & base & "\server.py"" --open", 0, False
