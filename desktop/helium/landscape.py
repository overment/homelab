"""Draw a still, scalable alpine print once at build time, never in the tab."""
from random import Random

rng = Random(42)
print('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1920 1080" preserveAspectRatio="none">')


def ridge(points, roughness):
    # Midpoint displacement adds crags at several scales to a hand-drawn skyline.
    def segment(x, y, end, target):
        if end - x < 2:
            yield f'{x:g},{y:.1f}'
            return
        mid = (x + end) // 2
        height = (y + target) / 2 + rng.uniform(-1, 1) * roughness * (end - x) ** 0.74
        yield from segment(x, y, mid, height)
        yield from segment(mid, height, end, target)

    return ' '.join(s for a, b in zip(points, points[1:]) for s in segment(*a, *b))


# The farthest ridges catch the most light. Each layer fades into valley mist.
layers = [
    ('#96829b', '#e7b5a1', 680, 0.76, [(0, 382), (302, 492), (511, 423), (639, 480), (739, 466), (894, 533), (1024, 506), (1162, 444), (1260, 473), (1500, 366), (1921, 442)]),
    ('#675f7c', '#c79496', 740, 0.68, [(0, 438), (330, 358), (434, 453), (533, 486), (681, 557), (764, 536), (967, 579), (1128, 504), (1247, 507), (1435, 394), (1643, 532), (1921, 358)]),
    ('#47435e', '#917898', 775, 0.55, [(0, 415), (194, 483), (340, 438), (460, 531), (588, 524), (750, 596), (944, 624), (1195, 545), (1347, 526), (1574, 395), (1726, 331), (1921, 428)]),
    ('#312f44', '#635976', 840, 0.39, [(0, 399), (198, 480), (365, 525), (628, 630), (863, 676), (1140, 619), (1379, 536), (1490, 551), (1727, 469), (1921, 452)]),
    ('#242334', '#443d58', 880, 0.22, [(0, 455), (151, 519), (305, 550), (519, 629), (790, 699), (973, 729), (1191, 680), (1423, 649), (1592, 567), (1841, 526), (1921, 497)]),
    ('#191921', '#131316', 940, 0.14, [(0, 539), (256, 625), (562, 714), (836, 758), (1188, 732), (1471, 650), (1656, 638), (1921, 560)]),
]
for i, (top, bottom, end, roughness, points) in enumerate(layers):
    start = min(y for _, y in points)
    print(f'<linearGradient id="g{i}" gradientUnits="userSpaceOnUse" x1="0" x2="0" y1="{start}" y2="{end}">'
          f'<stop stop-color="{top}"/><stop offset="1" stop-color="{bottom}"/></linearGradient>')
    print(f'<polygon fill="url(#g{i})" points="{ridge(points, roughness)} 1921,1080 0,1080"/>')
print('</svg>')
