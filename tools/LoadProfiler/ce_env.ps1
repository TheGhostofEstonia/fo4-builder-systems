# Environment for building CERemake with the portable toolchain in ceremake-build-tools (matches .github/workflows/build.yml).
$bt = 'C:\Users\taavi\source\ceremake-build-tools'
$env:CARGO_HOME = "$bt\cargo"
$env:RUSTUP_HOME = "$bt\rustup"
$env:RUSTFLAGS = '-C target-feature=+crt-static'
$env:PATH = "$bt\cargo\bin;$bt\xmake\xmake;" + $env:PATH
$env:XMAKE_GLOBALDIR = "$bt\xmake"
Set-Location 'C:\Users\taavi\source\ceremake-menu-fix'
