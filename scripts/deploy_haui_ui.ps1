# Chọn container cần cập nhật hoặc dùng -Restore để khôi phục giao diện.
param(
    [string]$Container = 'haui-webui',
    [switch]$Restore
)

$ErrorActionPreference = 'Stop'
$assetDirectory = Join-Path (Split-Path -Parent $PSScriptRoot) 'frontend'
$logoInstaller = Join-Path $PSScriptRoot 'install_haui_logo.py'
$buildDirectory = '/app/build'

# Dừng triển khai nếu lệnh Docker gặp lỗi.
function Invoke-Docker {
    & docker @args
    if ($LASTEXITCODE -ne 0) { throw "Docker command failed (exit $LASTEXITCODE)." }
}

# Chạy script đổi logo bằng Python trong container.
function Set-HaUILogo([string]$LogoPath) {
    Get-Content -Raw -LiteralPath $logoInstaller | docker exec -i $Container python - $LogoPath
    if ($LASTEXITCODE -ne 0) { throw 'Could not update the Open WebUI logo assets.' }
}

# Khôi phục HTML và logo đã lưu từ lần triển khai đầu.
if ($Restore) {
    Invoke-Docker exec $Container sh -c 'test -f /app/haui-ui-index.original.html && cp /app/haui-ui-index.original.html /app/build/index.html.haui-restore && mv /app/build/index.html.haui-restore /app/build/index.html'
    Set-HaUILogo '--restore'
    return
}

$stylesheet = Join-Path $assetDirectory 'haui-ui.css'
$script = Join-Path $assetDirectory 'haui-ui.js'
$logo = Join-Path $assetDirectory 'logo_haui.png'
# Khi nội dung đổi, mã băm đổi để trình duyệt tải file mới.
$styleVersion = (Get-FileHash -LiteralPath $stylesheet -Algorithm SHA256).Hash.Substring(0, 12).ToLowerInvariant()
$scriptVersion = (Get-FileHash -LiteralPath $script -Algorithm SHA256).Hash.Substring(0, 12).ToLowerInvariant()
$logoVersion = (Get-FileHash -LiteralPath $logo -Algorithm SHA256).Hash.Substring(0, 12).ToLowerInvariant()
$assetTarget = "$buildDirectory/haui-ui"

# Tạo thư mục trong container rồi chép CSS, JS và logo vào.
Invoke-Docker exec $Container mkdir -p $assetTarget
Invoke-Docker cp $stylesheet "${Container}:${assetTarget}/theme-$styleVersion.css"
Invoke-Docker cp $script "${Container}:${assetTarget}/home-$scriptVersion.js"
Invoke-Docker cp $logo "${Container}:${assetTarget}/logo-$logoVersion.png"
Set-HaUILogo "$assetTarget/logo-$logoVersion.png"

# Gắn CSS và JS HaUI vào trang sau khi đã chép đủ file.
$insertAssets = @'
from pathlib import Path
import re
import shutil
import sys

index = Path('/app/build/index.html')
backup = Path('/app/haui-ui-index.original.html')
original = index.read_text(encoding='utf-8')
# Xóa khối HaUI cũ để tránh tải trùng CSS và JS.
start, end = '<!-- haui-ui:start -->', '<!-- haui-ui:end -->'
html = re.sub(rf'\s*{re.escape(start)}.*?{re.escape(end)}', '', original, flags=re.DOTALL)
if html.count('</head>') != 1:
    raise SystemExit('The Open WebUI HTML head was not found.')

# Gắn mã băm vào URL các biểu tượng để trình duyệt tải bản mới.
style, script, logo = sys.argv[1:]
html = re.sub(r'<link\b[^>]*href="/static/favicon\.svg"[^>]*>\s*', '', html)
html = re.sub(
    r'(/static/(?:favicon(?:-96x96)?\.(?:png|ico)|apple-touch-icon\.png|splash(?:-dark)?\.png))'
    r'(?:\?haui=[a-f0-9]+)?',
    rf'\1?haui={logo}',
    html,
)
assets = (
    f'{start}\n'
    f'<link rel="stylesheet" href="/haui-ui/theme-{style}.css">\n'
    f'<script src="/haui-ui/home-{script}.js" data-logo-url="/haui-ui/logo-{logo}.png" defer></script>\n'
    f'{end}\n'
)
# Chỉ lưu bản HTML gốc ở lần cập nhật đầu.
if not backup.exists():
    shutil.copy2(index, backup)

# Ghi xong file tạm rồi mới thay HTML đang được phục vụ.
staged = index.with_name('index.html.haui-new')
staged.write_text(html.replace('</head>', assets + '</head>', 1), encoding='utf-8')
shutil.copymode(index, staged)
staged.replace(index)
'@

$insertAssets | docker exec -i $Container python - $styleVersion $scriptVersion $logoVersion
if ($LASTEXITCODE -ne 0) { throw 'Could not update the Open WebUI entry point.' }
