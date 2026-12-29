import warnings
from io import BytesIO

from PIL import Image, ImageOps

from loyalty.application.errors import InvalidImage

FORMATS = ("PNG", "JPEG", "WEBP")
MAX_SIDE = 2048
SIDE = 256


def read_image(raw: bytes) -> Image.Image:
    with (
        warnings.catch_warnings(action="error"),
        Image.open(BytesIO(raw), formats=FORMATS) as source,
    ):
        if max(source.size) > MAX_SIDE:
            raise InvalidImage
        source.seek(0)
        return ImageOps.exif_transpose(source).convert("RGBA")


def clean_logo(raw: bytes) -> bytes:
    try:
        image = read_image(raw)
    except Exception as exc:
        raise InvalidImage from exc
    framed = ImageOps.pad(image, (SIDE, SIDE), color=(0, 0, 0, 0))
    output = BytesIO()
    framed.save(output, "WEBP", quality=88)
    return output.getvalue()
