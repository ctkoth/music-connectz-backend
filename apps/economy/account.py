"""Account self-service: export my data + delete my account.

App-store required when you offer login (Apple 5.1.1(v), Google account-deletion
policy) and satisfies GDPR/CCPA access + erasure requests.
"""
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import (
    chinese_zodiac_for,
    Follow,
    ItemRating,
    JournalEntry,
    Post,
    BoardPost,
    GroupMessage,
    Message,
    PostDraft,
    PostSave,
    SocialComment,
    membership_for,
    profile_for,
    wallet_for,
)
from .personaz import personas_of


class AccountExportView(APIView):
    """GET → a JSON export of everything this account holds."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        u = request.user
        p = profile_for(u)
        w = wallet_for(u)
        m = membership_for(u)
        following = list(Follow.objects.filter(follower=u).values_list("following__username", flat=True))
        followers = list(Follow.objects.filter(following=u).values_list("follower__username", flat=True))
        return Response({
            "account": {"username": u.username, "email": u.email, "joined": u.date_joined.isoformat()},
            "membership": {"tier": m.tier, "lifetime": m.lifetime, "founding": m.founding},
            "wallet": {"money": w.money, "energy": w.energy, "spinaz": w.spinaz, "royalties": w.royalties},
            "profile": {
                "display_name": p.display_name, "bio": p.bio, "location": p.location,
                "gender": p.gender, "birthday": p.birthday, "sign": p.sign,
                "sign_cn": chinese_zodiac_for(p.birthday),
                "nationalities": p.nationalities, "traits": p.traits, "personas": personas_of(p),
                "links": p.links, "external_followers": p.external_followers,
            },
            "social": {"following": following, "followers": followers},
            "posts": list(Post.objects.filter(author=u).values("id", "title", "visibility", "created_at")),
            # The diary comes out WHOLE — the words, not a list of dates.
            #
            # Everything else here exports as metadata because the content is
            # already public or recoverable from the app. A journal entry is
            # neither: it exists nowhere else, nobody else can read it, and it
            # is the one thing on this account that would be genuinely lost.
            # An export that named the days and dropped the writing would be an
            # index to something it refused to hand over.
            #
            # This is the free floor under the Premium `journalz_export`, and
            # that gate's own refusal says so: what Premium buys is a formatted
            # file, never access to a member's own words.
            "journal": list(JournalEntry.everything.filter(author=u).values(
                "id", "day", "title", "body", "mood", "weather", "tags", "people",
                "place_name", "place_lat", "place_lng", "items", "visibility",
                "starred", "journal__name", "created_at", "trashed_at")),
            "ratings_given": list(ItemRating.objects.filter(user=u).values("item_id", "score")),
            # What they wrote, in both kinds of chat. The other person's half is the other person's.
            "messages_sent": list(Message.objects.filter(sender=u, deleted_at__isnull=True).values("recipient__username", "body", "items", "created_at")),
            "group_messages_sent": list(GroupMessage.objects.filter(sender=u, deleted_at__isnull=True).values("chat__name", "body", "items", "created_at")),
            "board_posts": list(BoardPost.objects.filter(user=u, deleted_at__isnull=True).values(
                "id", "board", "parent_id", "title", "body", "items", "poll", "created_at")),
            "post_drafts": list(PostDraft.objects.filter(user=u).values("payload", "post_at", "updated_at")),
            "saved_posts": list(PostSave.objects.filter(user=u).values("post_id", "created_at")),
            "comments": list(SocialComment.objects.filter(user=u).values("item_id", "body", "created_at")),
        })


class AccountDeleteView(APIView):
    """POST {confirm: "DELETE"} → permanently delete the account + its data.

    Cascades wipe profile, wallet, membership, posts, follows, ratings, comments,
    notifications, etc. Requires the exact confirmation string to avoid accidents.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        if str((request.data or {}).get("confirm", "")) != "DELETE":
            return Response({"detail": 'Send {"confirm": "DELETE"} to confirm.'}, status=status.HTTP_400_BAD_REQUEST)
        from apps.accounts.erasure import delete_user

        from .stripe_cancel import CancelFailed

        u = request.user
        username = u.username
        try:
            delete_user(u)  # billing stops first; the rows cascade; erasure.py takes the files
        except CancelFailed as exc:
            return Response({"detail": exc.detail}, status=status.HTTP_502_BAD_GATEWAY)
        return Response({"deleted": True, "username": username})
