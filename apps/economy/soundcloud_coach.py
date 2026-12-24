"""Fetch a member's OWN SoundCloud track, once, so the coach can hear it.

SoundCloud allowed this use on soundcloud/api#647. What was promised there, and
what this module holds to:

* only the member's own track, and only after they tap "Coach this track";
* their own authorisation, exchanged for a token that is used here and dropped;
* the audio is fetched once, handed to the coach and never stored by us;
* a 30-second preview is never scored as if it were the track.

NOTHING HERE HAS RUN AGAINST SOUNDCLOUD. Endpoint and field names come from
their issue tracker and announcements (AAC HLS replaced the MP3 streams), not
from a live reply. Every test mocks `requests`.
"""
import logging
import re
from urllib.parse import urljoin, urlparse

import requests
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.accounts.oauth import OAuthError, access_token_for

logger = logging.getLogger(__name__)

API = "https://api.soundcloud.com"
# The token goes to the API and to nobody else.
TOKEN_HOSTS = ("api.soundcloud.com",)
# Where their audio is served from. A link anywhere else is not followed.
AUDIO_HOSTS = (".soundcloud.com", ".sndcdn.com", ".soundcloud.cloud")
MAX_SEGMENTS = 2000
MAX_HOPS = 4
# A fetched stream shorter than this share of the track's own length is a preview.
WHOLE_TRACK = 0.9
NOTHING_CHARGED = " Nothing was charged. You can attach your own copy instead."


class Refused(Exception):
    def __init__(self, detail, status=400):
        super().__init__(detail)
        self.detail = detail + NOTHING_CHARGED
        self.status = status


def _allowed(url):
    u = urlparse(url)
    host = (u.hostname or "").lower()
    return u.scheme == "https" and (host in TOKEN_HOSTS or host.endswith(AUDIO_HOSTS))


def _get(url, token, deadline, **kw):
    """A GET that follows redirects itself, so every hop is checked and the
    token is only ever attached for the API host."""
    for _ in range(MAX_HOPS):
        if not _allowed(url):
            raise Refused("SoundCloud pointed somewhere this won't follow.", 502)
        if deadline.expired():
            raise Refused("SoundCloud was too slow to send the track.", 504)
        headers = {}
        if urlparse(url).hostname in TOKEN_HOSTS:
            headers["Authorization"] = f"OAuth {token}"
        try:
            r = requests.get(url, headers=headers, timeout=deadline.remaining(cap=15),
                             allow_redirects=False, **kw)
        except requests.RequestException:
            raise Refused("Could not reach SoundCloud.", 502)
        if r.status_code in (301, 302, 303, 307, 308):
            url = urljoin(url, r.headers.get("Location", ""))
            continue
        if r.status_code != 200:
            raise Refused("SoundCloud wouldn't send that track.", 502)
        return r, url
    raise Refused("SoundCloud redirected too many times.", 502)


def _json(url, token, deadline):
    r, _ = _get(url, token, deadline)
    try:
        body = r.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise Refused("SoundCloud returned something this couldn't read.", 502)
    return body


def _read(url, token, deadline, room):
    """The bytes at `url`, refused as soon as they pass `room`."""
    r, _ = _get(url, token, deadline, stream=True)
    out = bytearray()
    try:
        for chunk in r.iter_content(64 * 1024):
            out.extend(chunk)
            if len(out) > room:
                raise Refused("That track is bigger than the coach takes on your plan.", 413)
            if deadline.expired():
                raise Refused("SoundCloud was too slow to send the track.", 504)
    except requests.RequestException:
        raise Refused("SoundCloud stopped partway through the track.", 502)
    finally:
        r.close()
    return bytes(out)


def _hls(url, token, deadline, room):
    """(bytes, seconds, is_mp4) for an HLS playlist, its segments joined."""
    r, url = _get(url, token, deadline)
    lines = [l.strip() for l in r.text.splitlines() if l.strip()]
    if not lines or lines[0] != "#EXTM3U":
        raise Refused("SoundCloud's stream wasn't a playlist this can read.", 502)
    parts, seconds, init = [], 0.0, None
    for line in lines:
        if line.startswith("#EXT-X-KEY") and "METHOD=NONE" not in line:
            raise Refused("SoundCloud sends that track encrypted.", 422)
        if line.startswith("#EXT-X-STREAM-INF"):
            raise Refused("SoundCloud sent a kind of stream this can't read yet.", 502)
        if line.startswith("#EXT-X-MAP"):
            m = re.search(r'URI="([^"]+)"', line)
            init = m and m.group(1)
        elif line.startswith("#EXTINF:"):
            try:
                seconds += float(line[8:].split(",")[0])
            except ValueError:
                pass
        elif not line.startswith("#"):
            parts.append(line)
    if not parts or len(parts) > MAX_SEGMENTS:
        raise Refused("SoundCloud's stream wasn't one this can read.", 502)
    audio = bytearray()
    for part in ([init] if init else []) + parts:
        audio.extend(_read(urljoin(url, part), token, deadline, room - len(audio)))
    return bytes(audio), seconds, bool(init)


def fetch_own_track(sc_id, data, *, max_bytes, deadline):
    """An in-memory upload of the member's own track `sc_id`, or `Refused`.

    `data` carries the {code, redirect_uri, code_verifier} of an authorisation
    the client just completed. Nothing returned or raised holds the token.
    """
    if not str(sc_id).isdigit():
        raise Refused("That post doesn't say which SoundCloud track it is. Import it again.")
    try:
        token = access_token_for(
            "soundcloud", str(data.get("code") or ""),
            str(data.get("redirect_uri") or ""), str(data.get("code_verifier") or ""))
    except OAuthError as exc:
        raise Refused(str(exc))

    me = _json(f"{API}/me", token, deadline)
    track = _json(f"{API}/tracks/{int(sc_id)}", token, deadline)
    owner = (track.get("user") or {}).get("id")
    if not me.get("id") or owner != me.get("id"):
        raise Refused("That track isn't on the SoundCloud account you authorised. "
                      "Only your own tracks can be coached.", 403)
    if track.get("access") not in (None, "playable"):
        raise Refused("SoundCloud only offers a preview of that track here, and a "
                      "preview isn't your take.", 422)

    streams = _json(f"{API}/tracks/{int(sc_id)}/streams", token, deadline)
    url = streams.get("hls_aac_160_url") or streams.get("hls_aac_96_url")
    if not url:
        raise Refused("SoundCloud offered no full-length audio for that track.", 422)
    audio, seconds, is_mp4 = _hls(url, token, deadline, max_bytes)

    length = (track.get("duration") or 0) / 1000.0
    if length and seconds < length * WHOLE_TRACK:
        raise Refused("SoundCloud sent only part of that track, so it wasn't scored.", 422)
    ext, mime = ("m4a", "audio/mp4") if is_mp4 else ("aac", "audio/aac")
    name = re.sub(r"[^\w\- ]+", "", str(track.get("title") or "")).strip()[:80] or "track"
    return SimpleUploadedFile(f"{name}.{ext}", audio, content_type=mime)
