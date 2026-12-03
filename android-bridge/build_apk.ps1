param(
    [string]$SdkRoot = "C:\Users\Administrator\AppData\Local\Android\Sdk",
    [string]$BuildToolsVersion = "35.0.0",
    [string]$PlatformApi = "android-35"
)

$ErrorActionPreference = "Stop"

if (-not $env:JAVA_HOME) {
    $jdkJavac = Get-ChildItem -Path "C:\Program Files\Java" -Filter "javac.exe" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName
    if ($jdkJavac) {
        $env:JAVA_HOME = Split-Path (Split-Path $jdkJavac -Parent) -Parent
    }
}

$projectRoot = Split-Path -Parent $PSScriptRoot
$manifestPath = Join-Path $PSScriptRoot "AndroidManifest.xml"
$resDir = Join-Path $PSScriptRoot "res"
$srcDir = Join-Path $PSScriptRoot "src"
$keystorePath = Join-Path $projectRoot "local\android-bridge.jks"
$outDir = Join-Path $projectRoot "Codex-Temp"
$outApk = Join-Path $outDir "jlw-p7-bridge-v0.1.1.apk"

$androidJar = Join-Path $SdkRoot "platforms\$PlatformApi\android.jar"
$buildToolsDir = Join-Path $SdkRoot "build-tools\$BuildToolsVersion"
$aapt2 = Join-Path $buildToolsDir "aapt2.exe"
$d8 = Join-Path $buildToolsDir "d8.bat"
$zipalign = Join-Path $buildToolsDir "zipalign.exe"
$apksigner = Join-Path $buildToolsDir "apksigner.bat"

foreach ($req in @($androidJar, $aapt2, $d8, $zipalign, $apksigner, $keystorePath)) {
    if (-not (Test-Path $req)) {
        throw "缺少构建依赖: $req"
    }
}

$workDir = Join-Path $env:TEMP "jlw-p7-bridge-build"
if (Test-Path $workDir) {
    Remove-Item -Recurse -Force $workDir
}
$stageManifest = Join-Path $workDir "AndroidManifest.xml"
$stageResDir = Join-Path $workDir "res"
$stageSrcDir = Join-Path $workDir "src"
$stageKeystore = Join-Path $workDir "bridge.jks"
$compiledResDir = Join-Path $workDir "compiled-res"
$genSrcDir = Join-Path $workDir "gen-src"
$classesDir = Join-Path $workDir "classes"
$dexDir = Join-Path $workDir "dex"
New-Item -ItemType Directory -Force -Path $compiledResDir, $genSrcDir, $classesDir, $dexDir, $outDir | Out-Null

# Stage inputs into pure ASCII temp directory so Win32 tools (aapt2/apksigner) avoid CJK path issues.
Copy-Item -Force $manifestPath $stageManifest
Copy-Item -Recurse -Force $resDir $stageResDir
Copy-Item -Recurse -Force $srcDir $stageSrcDir
Copy-Item -Force $keystorePath $stageKeystore

Write-Output "[1/6] 编译 Android 资源 (aapt2 compile)..."
& $aapt2 compile --dir $stageResDir -o $compiledResDir
if ($LASTEXITCODE -ne 0) { throw "aapt2 compile 失败" }

$flatFiles = Get-ChildItem -Path $compiledResDir -Filter "*.flat" | ForEach-Object { $_.FullName }
$resApk = Join-Path $workDir "res-base.apk"

Write-Output "[2/6] 打包资源并生成 R.java (aapt2 link)..."
& $aapt2 link -I $androidJar --manifest $stageManifest --java $genSrcDir --min-sdk-version 26 --target-sdk-version 35 -o $resApk @flatFiles
if ($LASTEXITCODE -ne 0) { throw "aapt2 link 失败" }

Write-Output "[3/6] 编译 Java 源码 (javac --release 11)..."
$javaFiles = @()
$javaFiles += Get-ChildItem -Path $stageSrcDir -Filter "*.java" -Recurse | ForEach-Object { $_.FullName }
$javaFiles += Get-ChildItem -Path $genSrcDir -Filter "*.java" -Recurse | ForEach-Object { $_.FullName }
$argFile = Join-Path $workDir "sources.txt"
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllLines($argFile, $javaFiles, $utf8NoBom)

& javac --release 11 -encoding UTF-8 -classpath $androidJar -d $classesDir "@$argFile"
if ($LASTEXITCODE -ne 0) { throw "javac 编译失败" }

Write-Output "[4/6] 转换为 DEX (d8 --min-api 26)..."
$classFiles = Get-ChildItem -Path $classesDir -Filter "*.class" -Recurse | ForEach-Object { $_.FullName }
$d8ArgsFile = Join-Path $workDir "classes.txt"
[System.IO.File]::WriteAllLines($d8ArgsFile, $classFiles, $utf8NoBom)
$d8List = [System.IO.File]::ReadAllLines($d8ArgsFile)
& $d8 --min-api 26 --lib $androidJar --output $dexDir @d8List
if ($LASTEXITCODE -ne 0) { throw "d8 转换失败" }

$dexPath = Join-Path $dexDir "classes.dex"
if (-not (Test-Path $dexPath)) { throw "未生成 classes.dex" }

Write-Output "[5/6] 合并 DEX 并保留 resources.arsc 未压缩..."
$mergedApk = Join-Path $workDir "merged-unsigned.apk"
$alignedApk = Join-Path $workDir "aligned-unsigned.apk"
$signedApk = Join-Path $workDir "signed.apk"

$pyScript = @'
import sys, zipfile
res_apk, dex_path, out_apk = sys.argv[1], sys.argv[2], sys.argv[3]
with zipfile.ZipFile(res_apk, "r") as zin, zipfile.ZipFile(out_apk, "w") as zout:
    for info in zin.infolist():
        data = zin.read(info.filename)
        comp = zipfile.ZIP_STORED if info.filename == "resources.arsc" else info.compress_type
        zi = zipfile.ZipInfo(info.filename, info.date_time)
        zi.external_attr = info.external_attr
        zout.writestr(zi, data, compress_type=comp)
    zout.write(dex_path, "classes.dex", compress_type=zipfile.ZIP_DEFLATED)
'@
$pyMergePath = Join-Path $workDir "merge_apk.py"
[System.IO.File]::WriteAllText($pyMergePath, $pyScript, $utf8NoBom)

$venvPy = Join-Path $projectRoot ".venv\Scripts\python.exe"
if (Test-Path $venvPy) {
    & $venvPy $pyMergePath $resApk $dexPath $mergedApk
} else {
    & py -3 $pyMergePath $resApk $dexPath $mergedApk
}
if ($LASTEXITCODE -ne 0) { throw "合并 classes.dex 失败" }

Write-Output "[6/6] zipalign 对齐与 apksigner 签名..."
& $zipalign -f -p 4 $mergedApk $alignedApk
if ($LASTEXITCODE -ne 0) { throw "zipalign 失败" }

& $apksigner sign --ks $stageKeystore --ks-key-alias jlwbridge --ks-pass pass:jlwbridge123 --key-pass pass:jlwbridge123 --out $signedApk $alignedApk
if ($LASTEXITCODE -ne 0) { throw "apksigner sign 失败" }

& $apksigner verify --verbose $signedApk
if ($LASTEXITCODE -ne 0) { throw "apksigner verify 失败" }

Copy-Item -Force $signedApk $outApk

Write-Output "APK 构建成功: $outApk"
Get-Item $outApk | Select-Object FullName, Length, LastWriteTime
