"""Image conversion keeps the EXIF orientation of phone photos."""

from __future__ import annotations

from PIL import Image

from converter.mixins.image_converters import ImageConverters


def test_image_convert_applies_exif_orientation(tmp_path):
    src = tmp_path / "phone.jpg"
    exif = Image.Exif()
    exif[0x0112] = 6  # stored landscape, shown rotated 90 degrees
    Image.new("RGB", (40, 20), "red").save(src, exif=exif.tobytes())
    dst = tmp_path / "phone.png"

    assert ImageConverters()._image_convert(str(src), str(dst), "image_to_png")

    with Image.open(dst) as out:
        assert out.size == (20, 40)
