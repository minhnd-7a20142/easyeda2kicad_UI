$ErrorActionPreference = "Stop"
Push-Location $PSScriptRoot
try {
    if (-not (Test-Path WebView2Loader.dll)) {
        $zip = Join-Path $PSScriptRoot '..\.tools\webview2.zip'
        New-Item -Force -ItemType Directory ..\.tools | Out-Null
        Invoke-WebRequest 'https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/1.0.2903.40/microsoft.web.webview2.1.0.2903.40.nupkg' -OutFile $zip
        if ((Get-FileHash $zip).Hash -ne 'EF128016DD1E51C59178C827ED5B8AA3322C57AFA8675D930F8109505542AD74') { throw "WebView2 package checksum mismatch" }
        Expand-Archive $zip ..\.tools\webview2 -Force
        Copy-Item ..\.tools\webview2\build\native\x64\WebView2Loader.dll .
    }
    npm.cmd ci --prefix viewer --no-audit --no-fund
    if ($LASTEXITCODE) { throw 'npm ci failed' }
    New-Item -ItemType Directory -Force ui\preview3d | Out-Null
    & .\viewer\node_modules\.bin\esbuild.cmd viewer\viewer.mjs --bundle --minify --format=esm --outfile=ui/preview3d/viewer.js
    if ($LASTEXITCODE) { throw 'esbuild failed' }
    Copy-Item viewer\step-worker.js,viewer\node_modules\occt-import-js\dist\occt-import-js.*,viewer\node_modules\occt-import-js\dist\license* ui\preview3d -Force
    Copy-Item viewer\node_modules\three\LICENSE ui\preview3d\license.three.txt -Force
} finally { Pop-Location }
