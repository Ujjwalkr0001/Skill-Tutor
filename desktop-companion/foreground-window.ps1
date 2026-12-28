Add-Type -TypeDefinition @'
using System;
using System.Text;
using System.Runtime.InteropServices;
public static class ForegroundWindowInfo {
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int GetWindowText(IntPtr handle, StringBuilder text, int capacity);
}
'@

$lastHandle = [IntPtr]::Zero
$lastTitle = ''
while ($true) {
  $handle = [ForegroundWindowInfo]::GetForegroundWindow()
  if ($handle -ne [IntPtr]::Zero) {
    $titleBuffer = New-Object System.Text.StringBuilder 1024
    [void][ForegroundWindowInfo]::GetWindowText($handle, $titleBuffer, $titleBuffer.Capacity)
    $title = $titleBuffer.ToString().Trim()
    if ($title -and ($handle -ne $lastHandle -or $title -ne $lastTitle)) {
      @{title = $title; handle = $handle.ToInt64()} | ConvertTo-Json -Compress
      $lastHandle = $handle
      $lastTitle = $title
    }
  }
  Start-Sleep -Milliseconds 450
}
