#!/usr/bin/env python3
"""Measure the whole preview, not the clothing. No network or model."""
import colorsys
import json
import subprocess
import sys
from collections import Counter


def analyse(path):
    pixels = subprocess.check_output([
        'magick.exe' if sys.platform == 'win32' else '/usr/bin/convert', '-limit', 'memory', '96MiB', '-limit', 'disk', '0',
        'jpg:' + path, '-colorspace', 'sRGB', '-resize', '48x48!',
        '-depth', '8', 'rgb:-'
    ], timeout=5, stderr=subprocess.DEVNULL)
    if len(pixels) != 48*48*3:
        raise ValueError('invalid RGB preview')
    colors = Counter()
    light = 0
    for r,g,b in zip(*[iter(pixels)]*3):
        h,s,v = colorsys.rgb_to_hsv(r,g,b)
        light += .2126*r + .7152*g + .0722*b
        if v < 40:
            color = '黑'
        elif s < .15:
            color = '白' if v > 210 else '灰'
        else:
            color = '红橙黄绿青蓝紫粉红'[sum(h*360 >= t for t in (15,45,70,165,195,255,292,345))]
        colors[color] += 1
    level = light / (48*48)
    tone = '明亮' if level > 170 else '偏暗' if level < 90 else '中等亮度'
    color, count = colors.most_common(1)[0]
    print(json.dumps([tone, color+'色调' if count >= 48*48*.35 else '多色调'],ensure_ascii=False))


if __name__ == '__main__':
    analyse(sys.argv[1])
