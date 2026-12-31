"""Create a deterministic loader-test bundle, not a Marketplace release asset."""
from ast import parse
from hashlib import sha256
from io import BytesIO
from json import loads
from pathlib import Path
from struct import unpack
import sys
from zipfile import ZIP_STORED, ZipFile, ZipInfo

ROOT = Path("custom_components/running_log")
BRANDS = {
    f"brand/{theme}{shape}{density}.png": (width * scale, height * scale)
    for theme in ("", "dark_")
    for shape, width, height in (("icon", 256, 256), ("logo", 760, 180))
    for density, scale in (("", 1), ("@2x", 2))
}
FILES = {
    "__init__.py", "application.py", "config_flow.py", "domain.py", "manifest.json", "repository.py",
    "sensor.py", "services.py", "services.yaml", "reporting.py", "settings.py", "static/running-log.js",
    "static/transport.js", "translations/en.json", *BRANDS,
}


def build():
    out = BytesIO()
    with ZipFile(out, "w", compression=ZIP_STORED) as archive:
        for relative in sorted(FILES):
            file = ROOT / relative
            assert file.is_file() and not file.is_symlink(), file
            info = ZipInfo(file.as_posix(), (1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, file.read_bytes())
    return out.getvalue()


actual = {file.relative_to(ROOT).as_posix() for file in ROOT.rglob("*") if file.is_file() and "__pycache__" not in file.parts}
assert actual == FILES, sorted(actual ^ FILES)
manifest = loads((ROOT / "manifest.json").read_text())
hacs = loads(Path("hacs.json").read_text())
assert hacs == {"name": "Running Log", "homeassistant": "2026.12.4"}
for name, dimensions in BRANDS.items():
    png = (ROOT / name).read_bytes()
    assert png[:16] == b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR", name
    assert unpack(">II", png[16:24]) == dimensions and png[24:26] == b"\x08\x06", name
    assert png.endswith(b"\0\0\0\0IEND\xaeB`\x82"), name
assert (ROOT / "brand/icon.png").read_bytes() == Path("brand/icon.png").read_bytes()
assert manifest["domain"] == ROOT.name and manifest["name"] == hacs["name"]
assert manifest["version"] == "0.2.7"
assert manifest["config_flow"] and manifest["requirements"] == []
assert set(manifest["dependencies"]) == {"http", "websocket_api"}
assert "/running_log/ui/running-log.js" in (ROOT / "__init__.py").read_text()
translations = loads((ROOT / "translations/en.json").read_text())
assert len(translations["entity"]["sensor"]) == 6
assert sys.argv[1:] in ([], ["--ha-services"])
if sys.argv[1:]:
    from yaml import safe_load

    actions = safe_load((ROOT / "services.yaml").read_text())
    assert set(actions) == {"get_write_context", "add_activity", "update_activity", "delete_activity"}
    for action in ("add_activity", "update_activity", "delete_activity"):
        assert actions[action]["fields"]["stream_epoch"]["required"] is True
for file in sorted(ROOT.glob("*.py")):
    parse(file.read_text(), filename=str(file))

payload = build()
assert payload == build()
with ZipFile(BytesIO(payload)) as archive:
    assert archive.testzip() is None
    assert archive.namelist() == [(ROOT / name).as_posix() for name in sorted(FILES)]
    assert all(archive.read(name) == Path(name).read_bytes() for name in archive.namelist())
output = Path(".run/artifacts") / f'running-log-{manifest["version"]}-fixture.zip'
output.write_bytes(payload)
print(f"{len(FILES)} runtime files; SHA-256 {sha256(payload).hexdigest()}  {output}")
