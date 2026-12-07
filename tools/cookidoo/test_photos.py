import asyncio

import aiohttp
import pytest

from cookidoo import photos

from .conftest import RECIPE, Http


def test_only_sane_images_are_kept():
    assert photos.photo("image/jpeg", b"x") == b"x"
    assert photos.photo("text/html", b"x") is None
    assert photos.photo("image/jpeg", b"x" * (photos.MAX_IMAGE + 1)) is None


def test_a_download_is_read_whole_and_capped():
    async def chunks(*parts):
        for part in parts:
            yield part

    assert asyncio.run(photos.body(chunks(b"ab", b"cd", b"ef"))) == b"abcdef"
    big = asyncio.run(photos.body(chunks(*[b"x" * 2**20] * 20)))
    assert photos.MAX_IMAGE < len(big) <= photos.MAX_IMAGE + 2**20 and photos.photo("image/jpeg", big) is None


def test_a_photo_that_is_gone_is_skipped():
    gone = aiohttp.ClientResponseError(None, (), status=404)
    assert asyncio.run(photos.photos(Http(gone), RECIPE)) == {}


def test_an_unreachable_photo_host_fails_the_sync():
    with pytest.raises(aiohttp.ClientConnectionError):
        asyncio.run(photos.photos(Http(aiohttp.ClientConnectionError("name not found")), RECIPE))
