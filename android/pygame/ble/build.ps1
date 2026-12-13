# Rebuild a development APK with JDK 17, Android platform 33 and Build Tools 33.0.2.
param(
    [string]$Jdk = $env:JAVA_HOME,
    [string]$Tools = "$env:ANDROID_HOME\build-tools\33.0.2",
    [string]$Platform = "$env:ANDROID_HOME\platforms\android-33",
    [string]$Key = "$HOME\.android\dillis-ble-debug.p12"
)
$ErrorActionPreference = "Stop"
$out = Join-Path $env:TEMP ("dillis-ble-" + [guid]::NewGuid())
$classes = New-Item -ItemType Directory -Path "$out\classes" -Force
$android = Join-Path $Platform "android.jar"
$apk = Join-Path $PSScriptRoot "..\DillisBLE.apk"

function Invoke-BuildTool([string]$ToolPath) {
    & $ToolPath @args
    if ($LASTEXITCODE -ne 0) { throw "Failed to run $ToolPath" }
}

Invoke-BuildTool "$Jdk\bin\javac.exe" --release 8 -encoding UTF-8 -cp $android -d $classes.FullName "$PSScriptRoot\Main.java"
Invoke-BuildTool "$Jdk\bin\jar.exe" cf "$out\code.jar" -C $classes.FullName .
Invoke-BuildTool "$Jdk\bin\java.exe" -cp "$Tools\lib\d8.jar" com.android.tools.r8.D8 --min-api 33 --lib $android --output $out "$out\code.jar"
Invoke-BuildTool "$Tools\aapt2.exe" link -I $android --manifest "$PSScriptRoot\AndroidManifest.xml" -o "$out\base.apk"
Invoke-BuildTool "$Jdk\bin\jar.exe" uf "$out\base.apk" -C $out classes.dex
Invoke-BuildTool "$Tools\zipalign.exe" 4 "$out\base.apk" "$out\aligned.apk"

# A development key stays outside the checkout. Retain it to install later
# builds over this one. Use a separate private release key for distribution.
if (!(Test-Path -LiteralPath $Key)) {
    New-Item -ItemType Directory -Path (Split-Path $Key) -Force | Out-Null
    Invoke-BuildTool "$Jdk\bin\keytool.exe" -genkeypair -keystore $Key -storepass android -keypass android -alias dillis -keyalg RSA -keysize 2048 -validity 3650 -dname "CN=Dillis BLE Development"
}
Invoke-BuildTool "$Jdk\bin\java.exe" -jar "$Tools\lib\apksigner.jar" sign --ks $Key --ks-pass pass:android --v4-signing-enabled false --out "$out\signed.apk" "$out\aligned.apk"
Invoke-BuildTool "$Jdk\bin\java.exe" -jar "$Tools\lib\apksigner.jar" verify --verbose "$out\signed.apk"
Copy-Item -LiteralPath "$out\signed.apk" -Destination $apk
Get-FileHash -LiteralPath $apk
