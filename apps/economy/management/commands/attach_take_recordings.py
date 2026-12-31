"""Attach the kept recording to score posts that went up without one.

A take posted with its score used to be allowed to leave the recording out, so PostZ and Explore show
"SingZ take · 7.1/10" with nothing to play. New posts can no longer do that (`PostTakeView`). This
fixes the ones already there: for every post a take was posted as (`TakeScore.posted_post`), when
the post has no media and the take's own upload is still in storage, that upload becomes the post's
media — the recording that earned the score, never a stand-in.

Left alone, and reported:
  * a take that was never kept, or whose file is lost (`Upload.missing_since`) — there is nothing to attach;
  * a post that already has media of its own.

Some of these members unticked "the recording" on purpose. The post's own visibility still decides who can
play it, and `--write` is the deliberate act. Dry by default, like `reconcile_uploads` and `repair_profiles`.
"""
from django.core.management.base import BaseCommand

from apps.economy.models import Post, TakeScore
from apps.economy.takescorez import take_media


class Command(BaseCommand):
    help = "Attach each score post's kept recording to the post (--write to save)."

    def add_arguments(self, parser):
        parser.add_argument("--write", action="store_true", help="Save the changes. Without it, only reports.")

    def handle(self, *args, **opts):
        write = opts["write"]
        seen = attached = no_file = has_media = gone = 0
        rows = (TakeScore.everything.exclude(posted_post__isnull=True).select_related("upload", "user")
                .order_by("pk"))
        for take in rows.iterator(chunk_size=200):
            seen += 1
            post = Post.objects.filter(pk=take.posted_post, author_id=take.user_id).first()
            if post is None:
                gone += 1
                continue
            if post.media_url or any((it or {}).get("url") for it in (post.items or [])):
                has_media += 1
                continue
            media = take_media(take)
            if not media:
                no_file += 1
                continue
            attached += 1
            self.stdout.write(f"post {post.pk} <- {media['type']} of take {take.pk} ({post.visibility})")
            if write:
                post.media_url = media["url"][:500]
                post.media_type = media["type"]
                post.save(update_fields=["media_url", "media_type"])
        verb = "Attached" if write else "Would attach"
        self.stdout.write(f"{verb} {attached} of {seen} posted takes. Already had media: {has_media}. "
                          f"Nothing to attach (not kept or lost): {no_file}. Post gone: {gone}.")
        if not write and attached:
            self.stdout.write("Dry run — re-run with --write to save.")
