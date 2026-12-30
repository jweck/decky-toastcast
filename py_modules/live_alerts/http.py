"""Small blocking HTTPS GET. Only uses modules bundled with Decky Loader."""
import ssl
import urllib.request
import zlib

MAX_BYTES = 8 * 1024 * 1024
_context = None


def _ssl_context():
    global _context
    if _context is None:
        # Decky's frozen Python cannot find the system CA store by itself.
        try:
            import certifi
            _context = ssl.create_default_context(cafile=certifi.where())
        except (ImportError, OSError):
            _context = ssl.create_default_context()
    return _context


def get(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "decky-toastcast", "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(request, timeout=15, context=_ssl_context()) as response:
        body = response.read(MAX_BYTES + 1)
        zipped = response.headers.get("Content-Encoding") == "gzip"
    if zipped:
        unzip = zlib.decompressobj(wbits=31)
        body = unzip.decompress(body, MAX_BYTES + 1)
        if len(body) <= MAX_BYTES and not unzip.eof:
            raise ValueError("incomplete response")
    if len(body) > MAX_BYTES:
        raise ValueError("response too large")
    return body
