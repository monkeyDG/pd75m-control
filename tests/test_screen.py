import pytest
from PIL import Image
from pd75m import guard, packets as P, screen

RED, BLUE, BLACK = (255, 0, 0), (0, 0, 255), (0, 0, 0)


def flat(n, size=(8, 8)):
    return [Image.new("RGB", size, (i % 256, i // 256 * 40, 7)) for i in range(n)]


def save(path, ims, **kw):
    ims[0].save(path, save_all=True, append_images=ims[1:], **kw)
    return path


def test_long_gif_loads_and_plans(tmp_path):
    p = save(tmp_path / "a.gif", flat(300), duration=50)
    with pytest.raises(ValueError):
        screen.load(p)
    frames, delays = screen.load_all(p)
    assert len(frames) == 300 and set(delays) == {50}
    f, d = screen.plan(frames, delays)
    assert len(f) == 255 and sum(d) == 15000 and f[0] is frames[0]
    assert guard.check(P.lcd_upload(screen.build(f, d), 2)) == "lcd"


def test_load_all_has_a_limit(tmp_path):
    with pytest.raises(ValueError):
        screen.load_all(save(tmp_path / "a.gif", flat(12), duration=50), limit=11)


@pytest.mark.parametrize("ms,want", [(0, 100), (10, 100), (20, 30), (40, 40), (900, 500)])
def test_browser_timing(tmp_path, ms, want):
    p = save(tmp_path / "a.gif", flat(3), duration=ms)
    assert screen.load(p)[1] == [want] * 3


def test_plan_keeps_a_good_gif_unchanged():
    f = flat(172)
    assert screen.plan(f, [100] * 172) == (f, [100] * 172)


@pytest.mark.parametrize("n,ms,speed", [(200, 20, 1), (900, 33, 1), (100, 100, 4), (100, 100, .1), (3, 2000, 1),
                                        (77, 47, 1.3), (255, 30, .7)])
def test_plan_keeps_total_length_within_limits(n, ms, speed):
    f, d = screen.plan(flat(n), [ms] * n, speed=speed)
    assert 1 <= len(f) == len(d) <= 255 and all(30 <= x <= 500 for x in d)
    assert abs(sum(d) - n * ms / speed) <= 30
    P.lcd_image([bytes(32768)] * len(f), d)


def test_plan_mixed_timing_and_order():
    src = flat(400)
    f, d = screen.plan(src, [20, 60, 700, 35] * 100)
    at = [src.index(x) for x in f]
    assert at == sorted(at) and len(f) == 255 and abs(sum(d) - 81500) < 81500 * .1


def test_plan_trims_and_rejects_nonsense():
    src = flat(10)
    f, d = screen.plan(src, [100] * 10, start=2, end=5, speed=2)
    assert f == src[2:5] and d == [50] * 3
    for kw in (dict(start=5, end=5), dict(speed=0), dict(speed=-1), dict(speed=float("nan"))):
        with pytest.raises(ValueError):
            screen.plan(src, [100] * 10, **kw)
    with pytest.raises(ValueError):
        screen.plan(src, [100] * 9)
    assert screen.plan(src[:1], [5])[1] == [30]


def sprite(x, color):
    im = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
    im.paste(Image.new("RGBA", (32, 32), (*color, 255)), (x, 0))
    return im


@pytest.mark.parametrize("ext", ["gif", "png", "webp"])
def test_disposal_and_transparency(tmp_path, ext):
    kw = dict(disposal=2) if ext == "gif" else dict(lossless=True) if ext == "webp" else dict(disposal=1)
    p = save(tmp_path / f"a.{ext}", [sprite(0, RED), sprite(64, BLUE)], duration=80, **kw)
    (a, b), d = screen.load(p)
    assert d == [80, 80] and a.getpixel((16, 16)) == RED and b.getpixel((80, 16)) == BLUE
    assert a.getpixel((80, 16)) == b.getpixel((16, 16)) == BLACK, "old frame or transparency leaked through"


def test_apng_cover_picture_is_skipped(tmp_path):
    p = save(tmp_path / "a.png", flat(3), duration=70, default_image=True)
    assert len(screen.load(p)[0]) == 2


@pytest.mark.parametrize("size", [(1, 1), (5000, 1), (1, 5000), (300, 128), (128, 128), (57, 91)])
@pytest.mark.parametrize("fill", [False, True])
def test_odd_shapes(size, fill):
    out = screen.fit(Image.new("RGB", size, RED), fill)
    assert out.size == (128, 128) and out.getchannel("R").getextrema()[1] > 200
    if fill:
        assert min(out.getpixel(p)[0] for p in ((0, 0), (127, 0), (0, 127), (127, 127))) > 200


def test_damaged_file_is_a_clean_error(tmp_path):
    p = save(tmp_path / "a.gif", flat(5), duration=50)
    p.write_bytes(p.read_bytes()[:30])
    with pytest.raises((ValueError, OSError)):
        screen.load(p)
