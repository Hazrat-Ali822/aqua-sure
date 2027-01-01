"""Builds docs/AQUA_SURE_CEO_Message.png with headless Edge or Chrome. Needs Pillow."""

import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / "docs" / "AQUA_SURE_CEO_Message.png"
WIDTH, HEIGHT = 1600, 1200
# The photo is cut here, just above the hands; the cut sits on the bottom edge of the poster.
CROP_HEIGHT = 1520
FACE_BOX = (560, 240, 960, 760)
FACE_BRIGHTNESS = 1.14
BROWSERS = (
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
)

DROP = (
    '<svg viewBox="0 0 20 28"><path d="M10 0C10 0 0 12 0 18a10 10 0 0 0 20 0C20 12 10 0 10 0Z" '
    'fill="#54C8E8"/></svg>'
)

HTML = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&family=Manrope:wght@600;800&display=block" rel="stylesheet">
<style>
* {{ margin: 0; padding: 0; box-sizing: border-box }}
body {{ width: {WIDTH}px; height: {HEIGHT}px; overflow: hidden; position: relative; color: #fff;
  font-family: Inter, "Segoe UI", sans-serif;
  background: radial-gradient(70% 80% at 27% 36%, #0b6f9b 0%, #063B5C 55%, #042a43 100%) }}
.ring {{ position: absolute; border: 2px solid rgb(84 200 232 / 30%); border-radius: 50% }}
.mark {{ position: absolute; right: 70px; top: 120px; font: 800 340px/1 Georgia, serif; color: rgb(84 200 232 / 16%) }}
.text {{ position: absolute; left: 950px; top: 80px; width: 560px }}
.brand {{ font: 800 46px Manrope, "Segoe UI", sans-serif; letter-spacing: -.02em }}
.brand span {{ position: relative }}
.brand svg {{ position: absolute; width: 15px; left: 5px; top: -8px }}
h1 {{ font: 800 66px/1.1 Manrope, "Segoe UI", sans-serif; margin-top: 90px }}
h2 {{ font: 600 30px Manrope, "Segoe UI", sans-serif; color: #54C8E8; margin: 18px 0 34px }}
p {{ font-size: 24px; line-height: 1.6; color: #dcebf4; margin-bottom: 20px }}
.sign {{ margin-top: 40px; border-left: 4px solid #54C8E8; padding-left: 22px }}
.sign b {{ display: block; font: 800 36px Manrope, "Segoe UI", sans-serif }}
.sign span {{ font-size: 22px; color: #a9cbdd }}
.photo {{ position: absolute; left: -150px; bottom: 0; height: 1110px }}
.shade {{ position: absolute; left: 0; right: 0; bottom: 0; height: 160px;
  background: linear-gradient(transparent, rgb(3 30 49 / 60%)) }}
.phone {{ position: absolute; right: 60px; bottom: 44px; font: 600 26px Manrope, "Segoe UI", sans-serif;
  background: #0796C7; border-radius: 40px; padding: 14px 32px }}
</style></head><body>
<div class="ring" style="width:760px;height:760px;left:20px;top:90px"></div>
<div class="ring" style="width:960px;height:960px;left:-80px;top:-10px"></div>
<div class="mark">&ldquo;</div>
<img class="photo" src="photo.png" alt="">
<div class="shade"></div>
<div class="text">
  <div class="brand">Aqu<span>a{DROP}</span> Sure</div>
  <h1>Message from<br>the CEO</h1>
  <h2>Water you can trust.</h2>
  <p>At Aqua Sure, we believe clean drinking water is something every home and every
  office should be able to rely on.</p>
  <p>That is why we purify our water in our own plant, check every production batch and
  seal every bottle with care, from 500&nbsp;ml to 19&nbsp;litres.</p>
  <p>Our promise is simple: pure water, delivered on time, by people who value your trust.
  Thank you for choosing Aqua&nbsp;Sure.</p>
  <div class="sign"><b>Salman Farooq</b><span>Chief Executive Officer, AQUA SURE</span></div>
</div>
<div class="phone">0349 1804120</div>
</body></html>
"""


def prepare_photo(target: Path) -> None:
    """Crop above the hands and lift the face a little; the source photo stays as received."""
    photo = Image.open(HERE / "salman-farooq.webp").convert("RGBA")
    mask = Image.new("L", photo.size, 0)
    ImageDraw.Draw(mask).ellipse(FACE_BOX, fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(70))
    lifted = (
        ImageEnhance.Brightness(photo.convert("RGB"))
        .enhance(FACE_BRIGHTNESS)
        .convert("RGBA")
    )
    lifted.putalpha(photo.getchannel("A"))
    photo = Image.composite(lifted, photo, mask)
    photo.crop((0, 0, photo.width, CROP_HEIGHT)).save(target)


def main() -> None:
    browser = next(path for path in BROWSERS if path.is_file())
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        work = Path(temp)
        (work / "page.html").write_text(HTML, encoding="utf-8")
        prepare_photo(work / "photo.png")
        subprocess.run(
            [
                str(browser),
                "--headless=new",
                "--disable-gpu",
                "--hide-scrollbars",
                f"--user-data-dir={work / 'profile'}",
                f"--window-size={WIDTH},{HEIGHT}",
                "--virtual-time-budget=10000",
                f"--screenshot={OUT}",
                (work / "page.html").as_uri(),
            ],
            check=True,
            timeout=90,
        )
    print(OUT)


if __name__ == "__main__":
    main()
