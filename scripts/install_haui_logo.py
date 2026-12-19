"""Install or restore the logo assets on the local Open WebUI container."""

import shutil
import sys
from pathlib import Path


APP = Path('/app')
STATIC = APP / 'backend/open_webui/static'
BUILD = APP / 'build'
BACKUP = APP / 'haui-ui-original'

# Kích thước ảnh cho từng vị trí hiển thị logo.
PNG_SIZES = {
    STATIC / 'favicon.png': 512,
    STATIC / 'favicon-96x96.png': 96,
    STATIC / 'apple-touch-icon.png': 180,
    STATIC / 'web-app-manifest-192x192.png': 192,
    STATIC / 'web-app-manifest-512x512.png': 512,
    STATIC / 'logo.png': 500,
    STATIC / 'splash.png': 512,
    STATIC / 'splash-dark.png': 512,
    STATIC / 'swagger-ui/favicon.png': 64,
    BUILD / 'favicon.png': 512,
}
ICO = STATIC / 'favicon.ico'


# Ghi ảnh mới ra file tạm, giữ quyền cũ rồi thay file đích.
def replace_asset(path, write):
    staged = path.with_name(f'{path.name}.haui-new')
    write(staged)
    shutil.copymode(path, staged)
    staged.replace(path)


def install(source):
    from PIL import Image

    with Image.open(source) as uploaded:
        logo = uploaded.convert('RGBA')

    for path in (*PNG_SIZES, ICO):
        # Bỏ qua biểu tượng không có trong phiên bản Open WebUI này.
        if not path.is_file():
            continue
        original = BACKUP / path.relative_to(APP)
        # Giữ lại biểu tượng gốc để khôi phục khi cần.
        if not original.exists():
            original.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, original)

        if path == ICO:
            replace_asset(path, lambda staged: logo.save(
                staged, format='ICO', sizes=[(16, 16), (32, 32), (48, 48), (64, 64)]
            ))
        else:
            size = PNG_SIZES[path]
            resized = logo.resize((size, size), Image.Resampling.LANCZOS)
            replace_asset(path, lambda staged: resized.save(staged, format='PNG'))


if __name__ == '__main__':
    argument = sys.argv[1]
    # Dùng bản sao đã lưu khi chạy với --restore.
    if argument == '--restore':
        for destination in (*PNG_SIZES, ICO):
            original = BACKUP / destination.relative_to(APP)
            if original.is_file():
                replace_asset(destination, lambda staged: shutil.copyfile(original, staged))
    else:
        install(argument)
