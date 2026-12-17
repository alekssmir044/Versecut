"""Small, bounded reader for user-selected public lyric pages and LRCLIB."""
import gzip
import http.client
import io
import ipaddress
import re
import socket
import ssl
import threading
import time
from contextlib import closing
from dataclasses import dataclass
from urllib.parse import quote, urljoin, urlsplit


LIMIT = 4 * 1024 * 1024
CLIENT = "Versecut/1.0 (http://127.0.0.1/; local lyric editor)"
_catalogue_lock = threading.Lock()
_next_request = 0.0


@dataclass(frozen=True)
class Page:
    url: str
    mime: str
    content: bytes
    charset: str | None = None

    def text(self):
        # Older Russian lyrics sites still use Windows-1251.
        encodings = ["utf-8-sig"]
        if self.content.startswith((b'\xff\xfe', b'\xfe\xff')):
            encodings.insert(0, "utf-16")
        meta = re.search(rb"""charset\s*=\s*['"]?([\w-]+)""", self.content[:4096], re.I)
        for name in (self.charset, meta[1].decode('ascii') if meta else None):
            if name and re.fullmatch(r"(?:windows-125[0-8]|cp125[0-8]|koi8-r|iso-8859-\d+|shift_jis|gb18030|gbk|big5|euc-kr)", name, re.I):
                encodings.append(name)
        encodings.append("cp1251")
        for encoding in encodings:
            try:
                return self.content.decode(encoding)
            except (UnicodeError, LookupError):
                continue
        raise ValueError("Не удалось прочитать кодировку. Вставьте текст вручную.")


def split_url(url):
    if not isinstance(url, str) or not url or len(url) > 4096 or re.search(r"[\x00-\x1f\\\x7f]", url):
        raise ValueError("Введите ссылку на страницу песни.")
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").rstrip(".").encode("idna").decode("ascii").lower()
        port = {"https": 443, "http": 80}.get(parts.scheme)
        if (not port or parts.port not in (None, port) or parts.username is not None
                or not re.fullmatch(r"[a-z0-9.:-]+", host) or len(host)>253
                or host.endswith((".local", ".internal", ".localhost", ".home.arpa"))
                or ("." not in host and ":" not in host)):
            raise ValueError
    except (ValueError, UnicodeError):
        raise ValueError("Нужна публичная ссылка http или https без логина и нестандартного порта.") from None
    return parts, host, port


def _addresses(host, port):
    # Resolve once, reject mixed results, then connect to exactly the checked IP.
    results = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
    ips = []
    for _, _, _, _, address in results:
        ip = ipaddress.ip_address(address[0])
        if (not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback
                or ip.is_link_local or ip.is_unspecified or getattr(ip, "ipv4_mapped", None)
                or getattr(ip, "sixtofour", None) or getattr(ip, "teredo", None)
                or (ip.version == 6 and ip not in ipaddress.ip_network("2000::/3"))):
            raise ValueError("Ссылка ведёт во внутреннюю сеть. Выберите публичную страницу.")
        ips.append(str(ip))
    if not ips:
        raise ValueError("Адрес сайта не найден.")
    return sorted(set(ips), key=lambda item: ":" in item)


def _timeout(deadline):
    left = deadline - time.monotonic()
    if left <= 0:
        raise TimeoutError
    return min(8, left)


def _request(url, deadline):
    parts, host, port = split_url(url)
    ips = _addresses(host, port)
    path = quote(parts.path or "/", safe="/:@!$&'()*+,;=-._~%")
    if parts.query:
        path += "?" + quote(parts.query, safe="/?:@!$&'()*+,;=-._~%")
    headers = {"User-Agent": CLIENT, "Accept-Encoding": "identity", "Connection": "close",
               "Accept": "text/html, application/json, text/plain, text/vtt, */*;q=0.2"}
    with closing(http.client.HTTPConnection(host, port, timeout=_timeout(deadline))) as conn:
        for ip in ips[:3]:
            try:
                conn.sock = socket.create_connection((ip, port), timeout=min(4, _timeout(deadline)))
                break
            except OSError:
                if ip == ips[:3][-1]:
                    raise
        if parts.scheme == "https":
            conn.sock = ssl.create_default_context().wrap_socket(conn.sock, server_hostname=host)
            headers["Host"] = f"[{host}]" if ":" in host else host
        conn.sock.settimeout(_timeout(deadline))
        conn.request("GET", path, headers=headers)
        with conn.getresponse() as res:
            if res.status != 200:
                return res.status, res.headers, None
            mime = res.headers.get_content_type()
            if not (mime.startswith("text/") or mime in (
                    "application/json", "application/ld+json", "application/xhtml+xml",
                    "application/x-subrip", "application/octet-stream", "application/lrc",
                    "application/x-lrc", "audio/x-lrc")):
                raise ValueError("Ссылка должна вести на текст, субтитры или страницу песни.")
            if res.length and res.length > LIMIT:
                raise ValueError("Страница больше 4 МБ. Скопируйте только текст песни.")
            content = bytearray()
            while len(content) <= LIMIT:
                _timeout(deadline)
                block = res.read1(65536)
                if not block:
                    break
                content.extend(block)
            encoding = res.headers.get("Content-Encoding", "identity").lower()
            if encoding == "gzip":
                with gzip.GzipFile(fileobj=io.BytesIO(content)) as archive:
                    content = archive.read(LIMIT + 1)
            elif encoding != "identity":
                raise ValueError("Сайт вернул неподдерживаемое сжатие. Вставьте текст вручную.")
            if len(content) > LIMIT:
                raise ValueError("Страница больше 4 МБ. Скопируйте только текст песни.")
            return 200, res.headers, Page(url, mime, bytes(content), res.headers.get_content_charset())


def _catalogue_request(url, deadline):
    global _next_request
    with _catalogue_lock:
        delay = _next_request - time.monotonic()
        if delay > .5:
            raise ValueError(f"LRCLIB временно занят. Повторите через {int(delay)+1} с.")
        if delay > 0:
            time.sleep(delay)
        status, headers, page = _request(url, deadline)
        interval = .3
        if status in (429, 503):
            retry = headers.get("Retry-After", "")
            interval = (int(retry) if re.fullmatch(r"\d{1,8}", retry) else 10) + .4
        _next_request = time.monotonic() + interval
        return status, headers, page


def fetch(url):
    deadline = time.monotonic() + 18
    try:
        for _ in range(5):
            parts, host, _ = split_url(url)
            get = _catalogue_request if host == "lrclib.net" else _request
            status, headers, page = get(url, deadline)
            if status in (301, 302, 303, 307, 308) and headers.get("Location"):
                target = urljoin(url, headers["Location"])
                new_parts, _, _ = split_url(target)
                if parts.scheme == "https" and new_parts.scheme != "https":
                    raise ValueError("Сайт перенаправляет на незащищённую страницу.")
                url = target
                continue
            if status in (429, 503):
                raise ValueError("Сайт ограничил запросы. Попробуйте позже.")
            if status in (401, 403, 451):
                raise ValueError("Сайт не открыл страницу. Попробуйте поиск или вставьте текст вручную.")
            if status == 404:
                raise ValueError("Запись не найдена. Проверьте ссылку или воспользуйтесь поиском.")
            if status != 200:
                raise ValueError(f"Сайт ответил с ошибкой HTTP {status}.")
            return page
    except TimeoutError:
        raise ValueError("Сайт не успел ответить. Попробуйте ещё раз.") from None
    except (OSError, http.client.HTTPException, EOFError):
        raise ValueError("Не удалось прочитать страницу. Проверьте адрес и соединение.") from None
    raise ValueError("Слишком много перенаправлений. Укажите прямую ссылку на песню.")
