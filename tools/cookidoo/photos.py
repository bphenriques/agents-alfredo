"""Recipe photos: fetched within a size limit, and kept only when they are images."""

import aiohttp


MAX_IMAGE = 10 * 2**20


async def body(chunks):
    """A whole download, stopping just past MAX_IMAGE. (aiohttp's read(n) returns up to n bytes, often one chunk.)"""
    data = b""
    async for chunk in chunks:
        data += chunk
        if len(data) > MAX_IMAGE:
            break
    return data


def photo(content_type, data):
    """A downloaded recipe photo, or None unless it is an image of a sane size."""
    return data if content_type.startswith("image/") and len(data) <= MAX_IMAGE else None


async def photos(http, recipes):
    """Each recipe's photo by id. A photo that is gone is skipped, and its copy keeps the one it has or goes without.
    A host that cannot be reached fails the sync, so a broken network is not taken for missing photos."""
    images = {}
    for r in [r for r in recipes if r["image"]]:
        try:
            async with http.get(r["image"]) as resp:
                resp.raise_for_status()
                data = photo(resp.content_type, await body(resp.content.iter_chunked(65536)))
                if data is not None:
                    images[r["id"]] = data
        except aiohttp.ClientResponseError:
            continue
    return images
