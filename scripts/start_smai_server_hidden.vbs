Option Explicit

Dim shell, filesystem, runner, powershell, exitCode

Set filesystem = CreateObject("Scripting.FileSystemObject")
runner = filesystem.BuildPath(filesystem.GetParentFolderName(WScript.ScriptFullName), "start_smai_runtime.ps1")
If Not filesystem.FileExists(runner) Then
    WScript.Quit 1
End If

Set shell = CreateObject("WScript.Shell")
powershell = shell.ExpandEnvironmentStrings("%SystemRoot%") & "\System32\WindowsPowerShell\v1.0\powershell.exe"
exitCode = shell.Run(Chr(34) & powershell & Chr(34) & _
    " -NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File " & _
    Chr(34) & runner & Chr(34), 0, True)
WScript.Quit exitCode
