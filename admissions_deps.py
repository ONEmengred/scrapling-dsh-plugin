"""固定本地研招解析库及其分发包校验值，保留原始许可和元数据。"""
from hashlib import sha256
from pathlib import Path
import sys

WHEELS = {
    'defusedxml-0.7.1-py2.py3-none-any.whl': 'a352e7e428770286cc899e2542b6cdaedb2b4953ff269a210103ec58f6198a61',
    'et_xmlfile-2.0.0-py3-none-any.whl': '7a91720bc756843502c3b7504c77b8fe44217c85c537d85037f0f536151b2caa',
    'openpyxl-3.1.5-py2.py3-none-any.whl': '5282c12b107bffeef825f4617dc029afaf41d0ea60823bbb665ef3079dc79de2',
    'pypdf-7.3.1-py3-none-any.whl': '2068a8b29c28e498eb1c1fe531c53ef8f9be323252cb42fb9b3d1d3190ea91c3',
    'xlrd-2.0.2-py2.py3-none-any.whl': 'ea762c3d29f4cca48d82df517b6d89fbce4db3107f9d78713e48cd321d5c9aa9',
}


def verify(directory):
    paths = []
    for name, expected in WHEELS.items():
        file = directory / name
        if file.is_symlink() or not file.is_file() or file.stat().st_size > 2_000_000 or sha256(file.read_bytes()).hexdigest() != expected:
            raise ImportError('研招解析依赖不完整或校验不符')
        paths.append(str(file))
    return paths


def load():
    paths = verify(Path(__file__).resolve().parent / 'vendor')
    sys.path[:0] = [p for p in paths if p not in sys.path]


if __name__ == '__main__':
    # 只在准备本地安装包时从 pip 下载目录复制，运行插件时不联网取依赖。
    from shutil import copyfileobj
    root = Path(__file__).resolve().parent
    dest = root / 'vendor'
    dest.mkdir(exist_ok=True)
    if dest.resolve() != dest:
        raise SystemExit('依赖目录不能指向其他位置')
    for file in verify(root / 'dist' / 'admissions-deps'):
        target = dest / Path(file).name
        if not target.exists():
            with open(file, 'rb') as source, target.open('xb') as output:
                copyfileobj(source, output)
    load()
    import pypdf, openpyxl, xlrd, defusedxml, et_xmlfile
    print('研招解析库已校验', pypdf.__version__, openpyxl.__version__, xlrd.__version__)
