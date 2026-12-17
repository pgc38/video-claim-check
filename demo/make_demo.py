"""Make demo.mp4: 24 seconds of made-up slides with small, easy to misread text."""
import os
import subprocess

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
SLIDES = [
    ("Deploy settings", ["RETRY_LlMIT=7", "pool_size = 48", "image: acme/worker:2.10.13-rc1", "commit 8f0O1lb7",
                         "timeout_ms = 15500", "region: ap-southeast-l", "cache_ttl = 3600s"]),
    ("Error log, 14:02 to 14:09", ["14:02:11 E1107 queue full (n=1024)", "14:03:48 E1170 lease lost id=0x7fB8e1",
                                   "14:06:02 W0032 retry 3/7 in 1550ms", "14:08:59 I0001 recovered, 98.61% ok"]),
    ("Monthly cost by job", ["parser-repair    $41.07", "nightly-audit    $14.70", "link-checker      $4.17",
                             "image-resize     $47.10", "total           $107.04"]),
]


def main():
    font, title = ImageFont.truetype(MONO, 19), ImageFont.truetype(MONO, 30)
    names = []
    for n, (head, lines) in enumerate(SLIDES):
        im = Image.new("RGB", (1920, 1080), "#f4f1ea")
        d = ImageDraw.Draw(im)
        d.text((140, 120), head, font=title, fill="#1c2430")
        for i, line in enumerate(lines):
            d.text((140 + 620 * (i % 2), 230 + 70 * i), line, font=font, fill="#5d6675")
        names.append(os.path.join(HERE, f"_slide{n}.png"))
        im.save(names[-1])
    args = [x for p in names for x in ("-loop", "1", "-t", "8", "-i", p)]
    graph = "".join(f"[{i}:v]" for i in range(len(names))) + f"concat=n={len(names)}:v=1[v]"
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args, "-filter_complex", graph, "-map", "[v]", "-r", "25",
                    "-pix_fmt", "yuv420p", "-crf", "30", os.path.join(HERE, "demo.mp4")], check=True)
    for p in names:
        os.remove(p)


if __name__ == "__main__":
    main()
