param(
  [Parameter(Mandatory = $true)]
  [string]$ImagePath
)

$ErrorActionPreference = "Stop"

try {
  Add-Type -AssemblyName System.Runtime.WindowsRuntime
  $null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
  $null = [Windows.Media.Ocr.OcrResult, Windows.Foundation, ContentType = WindowsRuntime]
  $null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType = WindowsRuntime]
  $null = [Windows.Graphics.Imaging.SoftwareBitmap, Windows.Foundation, ContentType = WindowsRuntime]
  $null = [Windows.Storage.StorageFile, Windows.Foundation, ContentType = WindowsRuntime]
  $null = [Windows.Storage.FileAccessMode, Windows.Foundation, ContentType = WindowsRuntime]
  $null = [Windows.Storage.Streams.IRandomAccessStream, Windows.Foundation, ContentType = WindowsRuntime]

  $asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq "AsTask" -and
    $_.IsGenericMethodDefinition -and
    $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
  })[0]

  function Await-WinRT($WinRtTask, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    return $netTask.Result
  }

  $resolved = (Resolve-Path -LiteralPath $ImagePath).Path
  $file = Await-WinRT ([Windows.Storage.StorageFile]::GetFileFromPathAsync($resolved)) ([Windows.Storage.StorageFile])
  $stream = Await-WinRT ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
  try {
    $decoder = Await-WinRT ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $bitmap = Await-WinRT ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
    try {
      $width = [double]$bitmap.PixelWidth
      $height = [double]$bitmap.PixelHeight
      if ($width -le 0 -or $height -le 0) {
        Write-Output "[]"
        exit 0
      }

      $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
      if ($null -eq $engine) {
        Write-Output "[]"
        exit 0
      }

      $ocrResult = Await-WinRT ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
      $words = New-Object System.Collections.Generic.List[object]

      foreach ($line in $ocrResult.Lines) {
        foreach ($word in $line.Words) {
          $rect = $word.BoundingRect
          $text = [string]$word.Text
          if ([string]::IsNullOrWhiteSpace($text)) { continue }
          $words.Add([pscustomobject]@{
            text = $text.Trim()
            nx1  = [math]::Round([double]$rect.X / $width, 4)
            ny1  = [math]::Round([double]$rect.Y / $height, 4)
            nx2  = [math]::Round(([double]$rect.X + [double]$rect.Width) / $width, 4)
            ny2  = [math]::Round(([double]$rect.Y + [double]$rect.Height) / $height, 4)
          })
        }
      }

      if ($words.Count -eq 0) {
        Write-Output "[]"
      } else {
        ConvertTo-Json -InputObject $words.ToArray() -Compress -Depth 3
      }
    } finally {
      $bitmap.Dispose()
    }
  } finally {
    $stream.Dispose()
  }
} catch {
  [Console]::Error.WriteLine("Line $($_.InvocationInfo.ScriptLineNumber): $($_.Exception.Message)")
  exit 1
}
