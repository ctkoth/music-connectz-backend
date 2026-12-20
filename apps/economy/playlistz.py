"""PlaylistZ — one running order across Music ConnectZ AND every distributor.

A member's catalogue is scattered: some of it is a post here, the rest is on
Spotify, YouTube, SoundCloud, Bandcamp. Every existing way to share "the set"
forces a choice of one platform and abandons the others. A playlist here mixes
them, in the order the member meant.

Two rules make it a junction instead of a terminus:

* **Every row says where it opens.** A post row carries `open_in` for the app
  and a `/p/<id>` link that works with no account; an outside row carries the
  distributor URL and its provider. Nothing in a playlist is a name you can't
  follow.
* **An outside link tallies like a profile link.** The same LinkCounter that
  counts clicks on a member's ProfileZ links counts these, so a playlist plays
  into reach and the +5⚡ click reward instead of leaking that value off to a
  page nobody here can measure.

Ratings and comments are NOT reimplemented. A playlist's `item_key` is
`playlist:<id>`, which is exactly the id space SocialView already serves, so it
gets RateZ and a comment thread by reusing what exists.
"""
from django.db import transaction
from django.db.models import Max
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .catalog import over_char_limit
from .links import safe_browsing_check
from django.contrib.auth import get_user_model

from .models import (
    PLAYLIST_MAX_ITEMS,
    LinkCounter,
    Playlist,
    PlaylistCollaborator,
    PlaylistItem,
    Post,
    blocked_user_ids,
    can_add_to_playlist,
    can_view_post,
    item_rating_median,
    link_provider,
    membership_for,
    notify,
)

User = get_user_model()

VISIBILITIES = {"public", "restricted", "private"}


def can_view_playlist(pl, user):
    """Mirrors can_view_post, plus: a collaborator can always see the list they
    were invited onto, even when it is private."""
    if pl.owner_id == getattr(user, "id", None):
        return True
    if pl.visibility == "public":
        return True
    if pl.visibility == "restricted":
        return bool(user and user.is_authenticated)
    return can_add_to_playlist(pl, user)


def item_dict(it, request=None):
    """One row, always carrying somewhere to go.

    A playlist that shows you a track and gives you no way to open it is a
    read-only surface, which is an unfinished one.
    """
    user = getattr(request, "user", None)
    out = {
        "id": it.id,
        "position": it.position,
        "kind": it.kind,
        "title": it.title,
        "artist": it.artist,
        # Who put it in. On a shared list this is the answer to "who added
        # this?", and it's what decides who may take it back out.
        "added_by": it.added_by.username if it.added_by else "",
        "added_at": it.added_at.isoformat(),
    }
    if user is not None and getattr(user, "is_authenticated", False):
        out["can_remove"] = (it.playlist.owner_id == user.id
                             or it.added_by_id == user.id
                             or bool(it.post_id and it.post and it.post.author_id == user.id))
    if it.kind == PlaylistItem.KIND_POST:
        post = it.post
        # A public playlist can hold a members-only post, and the row copied
        # that post's TITLE at add time — so a restricted post's name was
        # readable by anyone with the share link. The row still holds its place
        # in the running order; it just stops saying what it is.
        readable = bool(post) and can_view_post(post, user)
        out.update({
            "post_id": it.post_id,
            # A post can be deleted out from under a playlist. Say so rather
            # than rendering a blank row the owner can't explain.
            "available": bool(post),
            "readable": readable,
            "author": post.author.username if readable else "",
            "media_type": post.media_type if readable else "",
            "media_url": post.media_url if readable else "",
            "rating": item_rating_median(f"post:{post.id}") if readable else None,
            "open_in": "social:post",
            "url": f"/p/{it.post_id}" if readable and post.visibility == "public" else "",
        })
        if post and not readable:
            out["title"] = "Members-only track"
            out["artist"] = ""
    else:
        counter = LinkCounter.objects.filter(url=it.url).first()
        out.update({
            "url": it.url,
            "provider": it.provider,
            "available": True,
            # The same tally a ProfileZ link gets. A click from a playlist is
            # worth exactly what a click from a profile is worth.
            "clicks": counter.clicks if counter else 0,
            "safe": counter.safe if counter else True,
            "open_in": "external",
        })
    return out


def playlist_dict(pl, request=None, with_items=True):
    user = getattr(request, "user", None)
    items = list(pl.items.select_related("post", "post__author")) if with_items else []
    posts = sum(1 for i in items if i.kind == PlaylistItem.KIND_POST)
    out = {
        "id": pl.id,
        "owner": pl.owner.username,
        "mine": bool(user and user.is_authenticated and pl.owner_id == user.id),
        "title": pl.title,
        "description": pl.description,
        "cover_url": pl.cover_url,
        "visibility": pl.visibility,
        # RateZ and the comment thread ride on the existing item id space.
        "item_key": pl.item_key,
        "rating": item_rating_median(pl.item_key),
        "count": pl.items.count() if not with_items else len(items),
        "post_count": posts,
        "link_count": (len(items) - posts) if with_items else None,
        "created_at": pl.created_at.isoformat(),
        "updated_at": pl.updated_at.isoformat(),
        "collaborators": [c.user.username for c in
                          pl.collaborators.select_related("user")],
        # The owner sequences; a collaborator contributes. Two people fighting
        # over the running order means last-save-wins on somebody's set list.
        "can_add": can_add_to_playlist(pl, user),
        "can_reorder": bool(user and getattr(user, "is_authenticated", False)
                            and pl.owner_id == user.id),
    }
    if with_items:
        out["items"] = [item_dict(i, request) for i in items]
    return out


def _clean_visibility(raw, fallback="public"):
    v = str(raw or "").lower()
    return v if v in VISIBILITIES else fallback


class PlaylistsView(APIView):
    """GET the playlists I can see; POST creates one."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        blocked = blocked_user_ids(request.user)
        qs = (Playlist.objects.select_related("owner")
              .exclude(owner_id__in=blocked)
              .exclude(visibility="private")[:200])
        mine = Playlist.objects.select_related("owner").filter(owner=request.user)
        # A private list you were invited onto is one of YOUR playlists too —
        # it would be absurd to be a collaborator on something you can't find.
        joined = (Playlist.objects.select_related("owner")
                  .filter(collaborators__user=request.user))
        seen, out = set(), []
        for pl in list(mine) + list(joined) + list(qs):
            if pl.id in seen or not can_view_playlist(pl, request.user):
                continue
            seen.add(pl.id)
            out.append(playlist_dict(pl, request, with_items=False))
        return Response({"playlists": out})

    def post(self, request):
        d = request.data or {}
        title = str(d.get("title", "")).strip()
        if not title:
            return Response({"detail": "Give the playlist a name."},
                            status=status.HTTP_400_BAD_REQUEST)
        description = str(d.get("description", "") or "")
        cap = over_char_limit(description, membership_for(request.user).tier)
        if cap:
            return Response(
                {"detail": f"That description is over your {cap:,}-character limit — upgrade in MembershipZ for more room.",
                 "char_limit": cap},
                status=status.HTTP_400_BAD_REQUEST,
            )
        # ZodiacZ — the Goat arranges. The base is on the playlist existing;
        # the stretch (ten tracks) can only be true once items are added, so
        # it fires from the items endpoint rather than being guessed here.
        pl = Playlist.objects.create(
            owner=request.user, title=title[:160], description=description,
            cover_url=str(d.get("cover_url", ""))[:600],
            visibility=_clean_visibility(d.get("visibility")),
        )
        from .signbonus import try_award
        try_award(request.user, "playlist")
        if pl.visibility == "public":
            from .newpost_notify import announce_item
            announce_item(request.user, f"@{request.user.username} made a playlist: {pl.title[:60]}", f"playlist:{pl.pk}",
                          own_text=f"Your playlist is up: {pl.title[:60]}")
        return Response(playlist_dict(pl, request), status=status.HTTP_201_CREATED)


class PlaylistDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        pl = Playlist.objects.select_related("owner").filter(pk=pk).first()
        if not pl or not can_view_playlist(pl, request.user):
            return Response({"detail": "playlist not found"}, status=status.HTTP_404_NOT_FOUND)
        return Response(playlist_dict(pl, request))

    def patch(self, request, pk):
        pl = Playlist.objects.filter(pk=pk, owner=request.user).first()
        if not pl:
            return Response({"detail": "playlist not found"}, status=status.HTTP_404_NOT_FOUND)
        d = request.data or {}
        changed = []
        if isinstance(d.get("title"), str) and d["title"].strip():
            pl.title = d["title"].strip()[:160]
            changed.append("title")
        if isinstance(d.get("description"), str):
            cap = over_char_limit(d["description"], membership_for(request.user).tier)
            if cap:
                return Response(
                    {"detail": f"That description is over your {cap:,}-character limit — upgrade in MembershipZ for more room.",
                     "char_limit": cap},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            pl.description = d["description"]
            changed.append("description")
        if isinstance(d.get("cover_url"), str):
            pl.cover_url = d["cover_url"][:600]
            changed.append("cover_url")
        if d.get("visibility"):
            pl.visibility = _clean_visibility(d["visibility"], pl.visibility)
            changed.append("visibility")
        if changed:
            pl.save(update_fields=changed + ["updated_at"])
        return Response(playlist_dict(pl, request))

    def delete(self, request, pk):
        pl = Playlist.objects.filter(pk=pk, owner=request.user).first()
        if not pl:
            return Response({"detail": "playlist not found"}, status=status.HTTP_404_NOT_FOUND)
        pl.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class PlaylistItemsView(APIView):
    """POST adds a row — either a Music ConnectZ post or an outside link."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        pl = Playlist.objects.select_related("owner").filter(pk=pk).first()
        if not pl or not can_view_playlist(pl, request.user):
            return Response({"detail": "playlist not found"}, status=status.HTTP_404_NOT_FOUND)
        if not can_add_to_playlist(pl, request.user):
            return Response({"detail": "You're not a collaborator on this playlist."},
                            status=status.HTTP_403_FORBIDDEN)
        if pl.items.count() >= PLAYLIST_MAX_ITEMS:
            return Response({"detail": f"A playlist holds {PLAYLIST_MAX_ITEMS} tracks. Start another one.",
                             "max_items": PLAYLIST_MAX_ITEMS},
                            status=status.HTTP_400_BAD_REQUEST)

        d = request.data or {}
        kind = str(d.get("kind", "")).lower()
        if kind not in (PlaylistItem.KIND_POST, PlaylistItem.KIND_LINK):
            # Infer rather than refuse: a client that sent one of the two
            # obvious fields has already said which it meant.
            kind = PlaylistItem.KIND_POST if d.get("post_id") else PlaylistItem.KIND_LINK

        nxt = (pl.items.aggregate(m=Max("position"))["m"] or 0) + 1
        title = str(d.get("title", "") or "")[:200]
        artist = str(d.get("artist", "") or "")[:160]

        if kind == PlaylistItem.KIND_POST:
            post = Post.objects.select_related("author").filter(pk=d.get("post_id") or 0).first()
            if not post:
                return Response({"detail": "That post doesn't exist."},
                                status=status.HTTP_400_BAD_REQUEST)
            if not can_view_post(post, request.user):
                # You can't smuggle a post you can't see into a public playlist.
                return Response({"detail": "You can't add a post you can't view."},
                                status=status.HTTP_403_FORBIDDEN)
            if post.author_id != request.user.id and not post.allow_in_playlists:
                return Response(
                    {"detail": f"@{post.author.username} has this track switched off for other people's playlists."},
                    status=status.HTTP_403_FORBIDDEN,
                )
            item = PlaylistItem.objects.create(
                playlist=pl, position=nxt, kind=kind, post=post, added_by=request.user,
                title=title or post.title, artist=artist or post.author.username,
            )
        else:
            url = str(d.get("url", "")).strip()[:600]
            if not url.startswith(("http://", "https://")):
                return Response({"detail": "Paste a full link, starting with https://"},
                                status=status.HTTP_400_BAD_REQUEST)
            # Best-effort scan, same as ProfileZ links. A key-less deploy treats
            # links as unscanned rather than claiming they were checked.
            safe, threat = safe_browsing_check(url)
            if not safe:
                return Response({"detail": f"That link is flagged ({threat}) — it can't be added.",
                                 "threat": threat},
                                status=status.HTTP_400_BAD_REQUEST)
            LinkCounter.objects.get_or_create(
                owner=request.user, url=url,
                defaults={"safe": safe, "scanned": bool(threat) or safe, "threat": threat},
            )
            item = PlaylistItem.objects.create(
                playlist=pl, position=nxt, kind=kind, url=url, added_by=request.user,
                provider=link_provider(url), title=title, artist=artist,
            )

        pl.save(update_fields=["updated_at"])
        # ZodiacZ — the Goat's stretch. The owner's own set, ten deep. Counted
        # here because it is the only place the number can be true.
        if pl.owner_id == request.user.id and pl.items.count() >= 10:
            from .signbonus import try_award
            try_award(request.user, "playlist", stretch=True)
        if pl.owner_id != request.user.id:
            notify(pl.owner, "system",
                   f"@{request.user.username} added a track to '{pl.title}' 🎵",
                   actor=request.user, item_id=pl.item_key)
        # Being picked up for someone else's set is reach. It is also how an
        # author learns the remove lever exists, which is the whole reason
        # opt-out works without an approval queue nobody would ever drain.
        if item.post_id and item.post.author_id != request.user.id:
            notify(item.post.author, "system",
                   f"@{request.user.username} added '{item.post.title}' to the playlist '{pl.title}' 🎵",
                   actor=request.user, item_id=pl.item_key)
        return Response({"item": item_dict(item, request), "count": pl.items.count()},
                        status=status.HTTP_201_CREATED)


class PlaylistItemDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, pk, item_pk):
        pl = Playlist.objects.select_related("owner").filter(pk=pk).first()
        if not pl or not can_view_playlist(pl, request.user):
            return Response({"detail": "playlist not found"}, status=status.HTTP_404_NOT_FOUND)
        item = pl.items.filter(pk=item_pk).first()
        if not item:
            return Response({"detail": "track not found"}, status=status.HTTP_404_NOT_FOUND)
        # Three people may remove a row, and only three:
        #   the playlist owner   — it's their list
        #   whoever added it     — they can take back what they put in
        #   the post's author    — their work, wherever it ended up
        # A collaborator deleting somebody else's track would make a shared
        # list a place to be sabotaged.
        allowed = {pl.owner_id, item.added_by_id}
        if item.post_id and item.post:
            allowed.add(item.post.author_id)
        if request.user.id not in allowed:
            return Response({"detail": "Only the playlist owner or the person who added it can remove this."},
                            status=status.HTTP_403_FORBIDDEN)
        item.delete()
        pl.save(update_fields=["updated_at"])
        return Response({"count": pl.items.count()})


class PlaylistReorderView(APIView):
    """POST {order: [item_id, ...]} — the running order is the whole point."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        pl = Playlist.objects.filter(pk=pk, owner=request.user).first()
        if not pl:
            return Response({"detail": "playlist not found"}, status=status.HTTP_404_NOT_FOUND)
        raw = (request.data or {}).get("order") or []
        ids = []
        for x in raw:
            try:
                ids.append(int(x))
            except (TypeError, ValueError):
                continue
        owned = {i.id: i for i in pl.items.all()}
        with transaction.atomic():
            pos = 0
            for item_id in ids:
                item = owned.pop(item_id, None)
                if item is None:
                    continue
                pos += 1
                item.position = pos
                item.save(update_fields=["position"])
            # Anything the client didn't mention keeps its relative order at the
            # end, so a partial order can never drop a track off the list.
            for item in sorted(owned.values(), key=lambda i: (i.position, i.id)):
                pos += 1
                item.position = pos
                item.save(update_fields=["position"])
        pl.save(update_fields=["updated_at"])
        return Response(playlist_dict(pl, request))


class PublicPlaylistView(APIView):
    """GET /api/playlistz/<pk>/ — a shared playlist, no account needed.

    Same rule as a shared post: public opens for anyone, restricted is
    members-only, private answers 404 rather than confirming it exists.
    """

    permission_classes = [AllowAny]

    def get(self, request, pk):
        pl = Playlist.objects.select_related("owner").filter(pk=pk).first()
        if not pl or not can_view_playlist(pl, request.user):
            return Response({"detail": "playlist not found"}, status=status.HTTP_404_NOT_FOUND)
        data = playlist_dict(pl, request)
        # A stranger gets the running order and the links. Ownership flags and
        # the comment thread stay behind the login.
        data.pop("mine", None)
        data["public"] = True
        return Response(data)


class PlaylistCollaboratorsView(APIView):
    """Who else can add to this playlist.

    Invite-only. POST {username} adds a seat, DELETE {username} takes it back —
    and a collaborator can DELETE themselves, because being stuck on somebody
    else's list with no way off is not a feature.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        pl = Playlist.objects.select_related("owner").filter(pk=pk).first()
        if not pl or not can_view_playlist(pl, request.user):
            return Response({"detail": "playlist not found"}, status=status.HTTP_404_NOT_FOUND)
        return Response({
            "owner": pl.owner.username,
            "collaborators": [
                {"username": c.user.username,
                 "invited_by": c.invited_by.username if c.invited_by else "",
                 "added_at": c.added_at.isoformat()}
                for c in pl.collaborators.select_related("user", "invited_by")
            ],
        })

    def post(self, request, pk):
        pl = Playlist.objects.select_related("owner").filter(pk=pk, owner=request.user).first()
        if not pl:
            return Response({"detail": "playlist not found"}, status=status.HTTP_404_NOT_FOUND)
        username = str((request.data or {}).get("username", "")).strip()
        user = User.objects.filter(username__iexact=username).first()
        if not user:
            return Response({"detail": f"No member called '{username}'."},
                            status=status.HTTP_400_BAD_REQUEST)
        if user.id == pl.owner_id:
            return Response({"detail": "You already own this playlist."},
                            status=status.HTTP_400_BAD_REQUEST)
        if user.id in blocked_user_ids(request.user):
            return Response({"detail": "You can't collaborate with that member."},
                            status=status.HTTP_403_FORBIDDEN)
        _, created = PlaylistCollaborator.objects.get_or_create(
            playlist=pl, user=user, defaults={"invited_by": request.user})
        if created:
            # An invitation nobody is told about is not an invitation.
            notify(user, "system",
                   f"@{request.user.username} added you to the playlist '{pl.title}' 🎵",
                   actor=request.user, item_id=pl.item_key)
        return Response(playlist_dict(pl, request), status=status.HTTP_201_CREATED)

    def delete(self, request, pk):
        pl = Playlist.objects.select_related("owner").filter(pk=pk).first()
        if not pl:
            return Response({"detail": "playlist not found"}, status=status.HTTP_404_NOT_FOUND)
        username = str((request.data or {}).get("username", "")
                       or request.query_params.get("username", "")).strip()
        # No username given means "take me off this list".
        target = (User.objects.filter(username__iexact=username).first()
                  if username else request.user)
        if not target:
            return Response({"detail": "unknown member"}, status=status.HTTP_400_BAD_REQUEST)
        if pl.owner_id != request.user.id and target.id != request.user.id:
            return Response({"detail": "Only the owner can remove another collaborator."},
                            status=status.HTTP_403_FORBIDDEN)
        PlaylistCollaborator.objects.filter(playlist=pl, user=target).delete()
        # Their tracks stay. They contributed them to this set, and pulling the
        # set apart because somebody left is the owner's call, not a side
        # effect — the rows are still individually removable.
        return Response(playlist_dict(pl, request))


class PostPlaylistAppearancesView(APIView):
    """GET /api/economy/postz/<pk>/playlists/ — where my post ended up.

    An author who can switch appearances off, and remove individual rows, still
    needs to be able to SEE where their work is. A control you can't aim is not
    control.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        post = Post.objects.filter(pk=pk, author=request.user).first()
        if not post:
            return Response({"detail": "post not found"}, status=status.HTTP_404_NOT_FOUND)
        rows = (PlaylistItem.objects
                .filter(post=post)
                .select_related("playlist", "playlist__owner", "added_by"))
        out = []
        for it in rows:
            pl = it.playlist
            if pl.owner_id == request.user.id:
                continue        # my own lists aren't "appearances"
            out.append({
                "item_id": it.id,
                "playlist_id": pl.id,
                "playlist": pl.title,
                "owner": pl.owner.username,
                "visibility": pl.visibility,
                "added_by": it.added_by.username if it.added_by else "",
                "added_at": it.added_at.isoformat(),
                # Where to go pull it, using the same endpoint the owner uses.
                "remove_url": f"/api/economy/playlistz/{pl.id}/items/{it.id}/",
            })
        return Response({
            "post": post.title,
            "allow_in_playlists": post.allow_in_playlists,
            "appearances": out,
        })


class MyAppearancesView(APIView):
    """GET /api/economy/playlistz/appearances/ — every playlist of someone
    else's that any of my posts is in, in one call.

    Per-post lookups would make this N requests for a member with a catalogue,
    and a panel nobody loads is a control nobody uses.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        rows = (PlaylistItem.objects
                .filter(post__author=request.user)
                .exclude(playlist__owner=request.user)
                .select_related("playlist", "playlist__owner", "post", "added_by")
                .order_by("-added_at")[:200])
        out = []
        for it in rows:
            pl = it.playlist
            out.append({
                "item_id": it.id,
                "post_id": it.post_id,
                "post": it.post.title,
                "allow_in_playlists": it.post.allow_in_playlists,
                "playlist_id": pl.id,
                "playlist": pl.title,
                "owner": pl.owner.username,
                "visibility": pl.visibility,
                "added_by": it.added_by.username if it.added_by else "",
                "added_at": it.added_at.isoformat(),
            })
        return Response({"appearances": out})


def accrue_playlist_royalties_for_date(target_date):
    """Daily batch: accrue royalties from playlist plays.

    For each listen to a post on a public playlist where listener != creator
    and duration >= 10 seconds, accrue royalties. Royalty = CPM_BASE / 1000 × recency_boost.
    Create RoyaltyEntry and Transaction per creator. Return summary.

    Args:
        target_date: datetime.date object (usually yesterday)

    Returns:
        dict: {"accruals": N, "creators": N, "total_cents": N}
    """
    from datetime import timedelta
    from django.utils import timezone
    from django.db.models import Q
    from .models import ListenProgress, RoyaltyEntry, Transaction
    from .catalog import (
        PLAYLIST_CPM_BASE,
        PLAYLIST_RECENCY_BOOST_DAYS,
        PLAYLIST_RECENCY_BOOST_MULTIPLIER,
    )

    start_of_date = timezone.make_aware(
        timezone.datetime.combine(target_date, timezone.datetime.min.time())
    )
    end_of_date = start_of_date + timedelta(days=1)

    # Get all posts on public playlists (memoized for reuse)
    public_playlist_posts = set(
        PlaylistItem.objects.filter(
            playlist__visibility="public",
            kind=PlaylistItem.KIND_POST,
            post__isnull=False,
        ).values_list("post_id", flat=True)
    )

    if not public_playlist_posts:
        return {"accruals": 0, "creators": 0, "total_cents": 0}

    # Get all posts by id for quick lookup
    posts_by_id = {
        p.id: p for p in Post.objects.filter(id__in=public_playlist_posts)
    }

    # Find all ListenProgress for any post during the date with >= 10 seconds
    listens = ListenProgress.objects.filter(
        updated_at__gte=start_of_date,
        updated_at__lt=end_of_date,
        seconds__gte=10,  # At least 10 seconds listened
    ).select_related("user")

    # Group plays by creator
    accruals_by_creator = {}
    per_post = {}  # post_id -> [post, cents, plays]
    accrual_count = 0

    for listen in listens:
        # Parse item_id to extract post_id (format: "post:123", etc)
        parts = listen.item_id.split(":")
        if len(parts) < 2 or parts[0] != "post":
            continue

        try:
            post_id = int(parts[1])
        except (ValueError, IndexError):
            continue

        # Check if this post is on a public playlist
        if post_id not in posts_by_id:
            continue

        post = posts_by_id[post_id]

        # Somebody else's work posted with the "not mine" disclaimer earns its poster nothing as author.
        if getattr(post, "not_mine", False):
            continue

        # Skip if the listener is the creator — or anyone credited on the post,
        # since every one of them is now paid from its plays.
        if listen.user_id == post.author_id or listen.user.username in {
                c.get("username") for c in (post.contributors or []) if isinstance(c, dict)}:
            continue

        # Calculate royalty: 1 play × CPM / 1000 × recency_boost
        cpm_cents = PLAYLIST_CPM_BASE

        # Apply recency boost if post is fresh (< 7 days old)
        age = (timezone.now() - post.created_at).days
        if age < PLAYLIST_RECENCY_BOOST_DAYS:
            cpm_cents = int(cpm_cents * PLAYLIST_RECENCY_BOOST_MULTIPLIER)

        royalty_cents = max(1, int(cpm_cents / 1000))

        # Totalled per POST first and split once below, so a credited
        # contributor's share of many 1-cent plays isn't rounded away play by play.
        per_post.setdefault(post_id, [post, 0, 0])
        per_post[post_id][1] += royalty_cents
        per_post[post_id][2] += 1
        accrual_count += 1

    from .postsplit import post_shares
    from . import postparts
    from . import royaltyfactor as rf
    from .derivedroyalty import original_cut
    adjusted_posts = 0
    badge_cache, badge_bonus_cents = {}, 0
    originals = {}
    for post_id, (post, cents, plays) in per_post.items():
        # Corey's formula, (median − 5) × 10%: the post's own rating scales the pot, then each
        # credited person's rating in the skill they brought scales their share (never twice — a
        # deal's rated split already carries each person's rating). Neutral until enough
        # outsiders have rated.
        pf = rf.post_factor(post)
        from . import skillsplit
        contract = skillsplit.active(post)
        parts = [] if contract else postparts.parts_of(post)
        pots, pre_cut = None, cents
        if parts:
            # A track with parts is paid by part: each part's slice moves by ITS OWN outside rating (the track's rating
            # until it has one), and goes to the people credited on it (postparts.py).
            pots = postparts.part_pots(post, cents, pf, parts)
            cents = pre_cut = sum(p["pot"] for p in pots)
            if any(p["factor"] != 1.0 for p in pots):
                adjusted_posts += 1
        elif pf["factor"] != 1.0 and cents > 0:
            cents = max(1, round(cents * pf["factor"]))
            adjusted_posts += 1
        # CoverZ / RemixeZ: the original author's cut comes off the pot first (after the rating factor),
        # and the derivative's own people split what is left. A split of earned money, never new money.
        orig, cut = original_cut(post, cents, originals)
        if orig is not None:
            cents -= cut
            row = accruals_by_creator.setdefault(orig.id, {"total_cents": 0, "plays": 0, "posts": set()})
            row["total_cents"] += cut
            row["posts"].add(post_id)
        if contract:
            # A signed skill contract: each skill's agreed percent, moved by its own rating and scaled back to 100%
            # (skillsplit.py). The ratings are already in the split, so no haircut on top.
            entries = [(who, share, pf["applied"], pf["factor"]) for who, share in skillsplit.shares(post, cents)]
        elif pots is not None:
            entries = postparts.part_shares(pots, cents / pre_cut if pre_cut else 1.0)
        else:
            entries = []
            for who, share, basis in post_shares(post, cents):
                if share > 0 and basis != "rating":
                    h = rf.skill_haircut(post, who)
                    if h != 1.0:
                        share = max(1, round(share * h))
                entries.append((who, share, pf["applied"], pf["factor"]))
        counted = set()
        for who, share, gate, factor in entries:
            if share > 0:
                # A Brolic badge's bonus, same formula, only where outsiders have rated: the part itself for a track with
                # parts, the whole track otherwise (royaltyfactor.with_badge_bonus).
                boosted = rf.with_badge_bonus(share, rf.badge_bonus_pct(who, badge_cache), gate, factor)
                badge_bonus_cents += boosted - share
                share = boosted
            if share <= 0:
                continue
            row = accruals_by_creator.setdefault(who.id, {"total_cents": 0, "plays": 0, "posts": set()})
            row["total_cents"] += share
            if who.id not in counted:
                row["plays"] += plays
                counted.add(who.id)
            row["posts"].add(post_id)

    # Create RoyaltyEntry and Transaction for each creator
    created_count = 0
    total_cents = 0
    for creator_id, data in accruals_by_creator.items():
        try:
            creator = User.objects.get(id=creator_id)
        except User.DoesNotExist:
            continue

        amount_cents = data["total_cents"]
        if amount_cents <= 0:
            continue

        # Get creator's membership to calculate dev tax
        m = membership_for(creator)
        dev_rate = m.dev_tax_rate
        dev_cents = round(amount_cents * dev_rate)
        net_cents = amount_cents - dev_cents

        # Create RoyaltyEntry
        RoyaltyEntry.objects.create(
            user=creator,
            kind=RoyaltyEntry.KIND_ACCRUAL,
            amount_cents=net_cents,
            tax_cents=dev_cents,
            source=f"playlist_streams:{target_date.isoformat()}",
        )

        # Create Transaction for transparency
        Transaction.objects.create(
            user=creator,
            kind=Transaction.KIND_ROYALTY,
            resource=Transaction.RES_MONEY,
            amount_cents=net_cents,
            dev_tax_cents=dev_cents,
            note=f"Playlist royalties for {len(data['posts'])} posts ({data['plays']} plays)",
            app_key="playlistz",
            target=f"playlistz:royalties",
        )

        # Log dev tax to platform owner
        if dev_cents > 0:
            owner = User.objects.filter(is_staff=True, is_superuser=True).first()
            if owner:
                Transaction.objects.create(
                    user=owner,
                    kind=Transaction.KIND_INTELLIGENCE,
                    resource=Transaction.RES_MONEY,
                    amount_cents=dev_cents,
                    dev_tax_cents=0,
                    note=f"Playlist royalty dev tax from {creator.username}",
                    app_key="playlistz",
                    target=f"user:{creator_id}",
                )

        created_count += 1
        total_cents += amount_cents

    return {
        "accruals": accrual_count,
        "creators": created_count,
        "total_cents": total_cents,
        "rating_adjusted_posts": adjusted_posts,
        "badge_bonus_cents": badge_bonus_cents,
    }
