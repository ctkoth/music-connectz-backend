"""OCC's last tabs: Code editor, Output / Console, Search, TellZ and GitZ.

All five read or write rows OCC already keeps (OccFile, OccTask, OccOutput,
Post) and every one is the member's own: nothing here reaches another
member's rows.

* **Editor** — read, write, delete a file in a project. The path goes through
  `normalize_occ_path`, content is capped at `OCC_MAX_FILE_CHARS` and a project
  at the tier's file count. Only a NEW file is refused over the count.
* **Console** — what OCC printed: the detail of finished runs, newest first.
* **Search** — across tasks, work, files and the member's posts. Words only; no
  ranking, no model.
* **TellZ** — what the member input: prompts given to OCC and posts they made,
  per tab or across all. Premium (`features.tellz`).
* **GitZ** — local branches and commits over a project's files; every commit
  is also an OccTask (kind git) so it appears in TaskZ. StatZ (`features.gitz`).
  There is NO remote and no push: a push needs somebody's credentials and
  nothing here stores one. Restoring a commit overwrites the working files, so
  it refuses when they differ from the branch head unless `force` is sent.
"""
import re

from django.db import transaction
from django.db.models import Q
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .catalog import OCC_MAX_FILE_CHARS, OCC_PROJECT_FILES, TIER_FREE
from .features import can_use, gate_detail
from .models import (OccCommit, OccFile, OccGitHead, OccOutput, OccTask, Post,
                     membership_for, normalize_occ_path)

BRANCH_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,59}$")
MAX_COMMITS_PER_PROJECT = 200       # engine bound, not a tier
SEARCH_LIMIT = 20


def _project(request, src=None):
    raw = (src if src is not None else request.query_params.get("project")) or "main"
    return str(raw).strip()[:80] or "main"


def _tier(request):
    return membership_for(request.user).tier


def _locked(request, key):
    if can_use(_tier(request), key):
        return None
    return Response({"detail": gate_detail(key), "feature": key}, status=status.HTTP_403_FORBIDDEN)


class OccEditorView(APIView):
    """GET ?project= lists files (or ?path= reads one); PUT writes; DELETE removes."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        project = _project(request)
        qs = OccFile.objects.filter(user=request.user, project=project)
        path = request.query_params.get("path")
        if path:
            p = normalize_occ_path(path)
            f = qs.filter(path=p).first() if p else None
            if not f:
                return Response({"detail": "No such file."}, status=404)
            return Response({"project": project, "path": f.path, "content": f.content,
                             "updated_at": f.updated_at})
        tier = _tier(request)
        return Response({
            "project": project,
            "files": [{"path": f.path, "chars": len(f.content), "updated_at": f.updated_at}
                      for f in qs.only("path", "content", "updated_at")],
            "limit": OCC_PROJECT_FILES.get(tier, OCC_PROJECT_FILES[TIER_FREE]),
            "file_chars": OCC_MAX_FILE_CHARS,
        })

    def put(self, request):
        project = _project(request, request.data.get("project"))
        p = normalize_occ_path(request.data.get("path"))
        if not p:
            return Response({"detail": "That is not a usable file path."}, status=400)
        content = request.data.get("content", "")
        if not isinstance(content, str):
            return Response({"detail": "Content must be text."}, status=400)
        if len(content) > OCC_MAX_FILE_CHARS:
            return Response({"detail": f"A file holds at most {OCC_MAX_FILE_CHARS:,} characters. Nothing was saved."},
                            status=413)
        with transaction.atomic():
            existing = OccFile.objects.filter(user=request.user, project=project, path=p).first()
            if existing is None:
                limit = OCC_PROJECT_FILES.get(_tier(request), OCC_PROJECT_FILES[TIER_FREE])
                if OccFile.objects.filter(user=request.user, project=project).count() >= limit:
                    return Response({"detail": f"This project holds {limit:,} files on your plan. "
                                               "Every file you have stays; only a new one is refused."},
                                    status=402)
                OccFile.objects.create(user=request.user, project=project, path=p, content=content)
            else:
                existing.content = content
                existing.save(update_fields=["content", "updated_at"])
        return Response({"project": project, "path": p, "chars": len(content)})

    def delete(self, request):
        project = _project(request)
        p = normalize_occ_path(request.query_params.get("path"))
        n = OccFile.objects.filter(user=request.user, project=project, path=p).delete()[0] if p else 0
        if not n:
            return Response({"detail": "No such file."}, status=404)
        return Response(status=204)


class OccConsoleView(APIView):
    """What OCC printed: finished runs' output, newest first."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = OccTask.objects.filter(user=request.user).exclude(detail="").exclude(
            status=OccTask.STATUS_SUGGESTED)
        kind = request.query_params.get("kind")
        if kind in dict(OccTask.KIND_CHOICES):
            qs = qs.filter(kind=kind)
        return Response({"lines": [{
            "id": t.id, "title": t.title, "kind": t.kind, "status": t.status,
            "output": t.detail[:4000], "run_seconds": t.run_seconds,
            "at": t.finished_at or t.created_at,
        } for t in qs[:50]]})


class OccSearchView(APIView):
    """Words across tasks, work, files and posts. Own rows only."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        q = (request.query_params.get("q") or "").strip()[:100]
        if len(q) < 2:
            return Response({"detail": "Type at least two characters."}, status=400)
        u = request.user
        tasks = OccTask.objects.filter(user=u).filter(Q(title__icontains=q) | Q(detail__icontains=q))[:SEARCH_LIMIT]
        works = OccOutput.objects.filter(user=u).filter(
            Q(title__icontains=q) | Q(input_text__icontains=q) | Q(description__icontains=q))[:SEARCH_LIMIT]
        files = OccFile.objects.filter(user=u).filter(Q(path__icontains=q) | Q(content__icontains=q))[:SEARCH_LIMIT]
        posts = Post.objects.filter(author=u).filter(Q(title__icontains=q) | Q(description__icontains=q))[:SEARCH_LIMIT]
        return Response({"q": q, "results": (
            [{"kind": "task", "id": t.id, "title": t.title, "open_in": "occ", "target": "occ-taskz"} for t in tasks]
            + [{"kind": "work", "id": o.id, "title": o.title or o.input_text[:60], "open_in": "occ", "target": "occ-workz"} for o in works]
            + [{"kind": "file", "id": f.id, "title": f"{f.project}/{f.path}", "project": f.project, "path": f.path,
                "open_in": "occ", "target": "occ-editor"} for f in files]
            + [{"kind": "post", "id": p.id, "title": p.title, "open_in": "postz", "target": ""} for p in posts]
        )})


class TellzView(APIView):
    """What the member put in: OCC prompts and their posts, per tab or all."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        locked = _locked(request, "tellz")
        if locked:
            return locked
        tab = (request.query_params.get("tab") or "").strip()[:32]
        outs = OccOutput.objects.filter(user=request.user).exclude(input_text="")
        if tab:
            outs = outs.filter(tab=tab)
        rows = [{"kind": "prompt", "id": o.id, "text": o.input_text[:500], "tab": o.tab or "chat",
                 "at": o.created_at, "open_in": "occ", "target": "occ-workz"} for o in outs[:100]]
        if not tab:
            rows += [{"kind": "post", "id": p.id, "text": (p.title + " — " + p.description)[:500], "tab": "postz",
                      "at": p.created_at, "open_in": "postz", "target": ""}
                     for p in Post.objects.filter(author=request.user)[:100]]
        rows.sort(key=lambda r: r["at"], reverse=True)
        return Response({"entries": rows[:150], "tab": tab})


def _head(user, project):
    h = OccGitHead.objects.filter(user=user, project=project).first()
    return h.branch if h else "main"


def _tip(user, project, branch):
    return OccCommit.objects.filter(user=user, project=project, branch=branch).first()


def _tree(user, project):
    return {f.path: f.content for f in OccFile.objects.filter(user=user, project=project)}


def _diff(tree, snap):
    return {"added": sorted(set(tree) - set(snap)),
            "removed": sorted(set(snap) - set(tree)),
            "changed": sorted(p for p in set(tree) & set(snap) if tree[p] != snap[p])}


def _commit_dict(c):
    return {"id": c.id, "branch": c.branch, "message": c.message, "files": len(c.snapshot),
            "at": c.created_at, "task": c.task_id}


class GitzView(APIView):
    """GET status; POST {action: commit|branch|checkout}."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        locked = _locked(request, "gitz")
        if locked:
            return locked
        project = _project(request)
        branch = _head(request.user, project)
        tip = _tip(request.user, project, branch)
        branches = sorted(set(OccCommit.objects.filter(user=request.user, project=project)
                              .values_list("branch", flat=True)) | {branch})
        return Response({
            "project": project, "branch": branch, "branches": branches,
            "changes": _diff(_tree(request.user, project), tip.snapshot if tip else {}),
            "commits": [_commit_dict(c) for c in OccCommit.objects.filter(
                user=request.user, project=project, branch=branch)[:50]],
            "note": "Local only: commits and branches are kept here. There is no remote and no push.",
        })

    def post(self, request):
        locked = _locked(request, "gitz")
        if locked:
            return locked
        u = request.user
        project = _project(request, request.data.get("project"))
        action = request.data.get("action")
        branch = _head(u, project)
        tree = _tree(u, project)
        if action == "commit":
            msg = str(request.data.get("message") or "").strip()[:200]
            if not msg:
                return Response({"detail": "A commit needs a message."}, status=400)
            tip = _tip(u, project, branch)
            if tip and not any(_diff(tree, tip.snapshot).values()):
                return Response({"detail": "Nothing changed since the last commit."}, status=409)
            if OccCommit.objects.filter(user=u, project=project).count() >= MAX_COMMITS_PER_PROJECT:
                return Response({"detail": f"A project keeps at most {MAX_COMMITS_PER_PROJECT} commits."}, status=402)
            with transaction.atomic():
                task = OccTask.objects.create(user=u, title=f"Commit: {msg}", kind=OccTask.KIND_GIT,
                                              status=OccTask.STATUS_DONE, progress=100,
                                              git_repo=project, git_branch=branch)
                c = OccCommit.objects.create(user=u, project=project, branch=branch, message=msg,
                                             parent=tip, snapshot=tree, task=task)
                task.git_ref = str(c.id)
                task.save(update_fields=["git_ref"])
            return Response(_commit_dict(c), status=201)
        name = str(request.data.get("name") or request.data.get("branch") or "").strip()
        if action in ("branch", "checkout") and not BRANCH_RE.match(name):
            return Response({"detail": "Branch names use letters, numbers, . _ - and /."}, status=400)
        if action == "branch":
            if name == branch or OccCommit.objects.filter(user=u, project=project, branch=name).exists():
                return Response({"detail": "That branch already exists."}, status=409)
            tip = _tip(u, project, branch)
            with transaction.atomic():
                task = OccTask.objects.create(user=u, title=f"Branch: {name}", kind=OccTask.KIND_GIT,
                                              status=OccTask.STATUS_DONE, progress=100,
                                              git_repo=project, git_branch=name)
                OccCommit.objects.create(user=u, project=project, branch=name,
                                         message=f"Branch from {branch}", parent=tip,
                                         snapshot=tip.snapshot if tip else tree, task=task)
                OccGitHead.objects.update_or_create(user=u, project=project, defaults={"branch": name})
            return Response({"branch": name}, status=201)
        if action == "checkout":
            target = _tip(u, project, name)
            if target is None:
                return Response({"detail": "No such branch."}, status=404)
            tip = _tip(u, project, branch)
            dirty = any(_diff(tree, tip.snapshot if tip else {}).values())
            if dirty and not request.data.get("force"):
                return Response({"detail": "You have changes that are not committed. Commit them, or send force to "
                                           "overwrite them.", "changes": _diff(tree, tip.snapshot if tip else {})},
                                status=409)
            with transaction.atomic():
                OccFile.objects.filter(user=u, project=project).exclude(path__in=target.snapshot).delete()
                for p, text in target.snapshot.items():
                    OccFile.objects.update_or_create(user=u, project=project, path=p, defaults={"content": text})
                OccGitHead.objects.update_or_create(user=u, project=project, defaults={"branch": name})
            return Response({"branch": name, "files": len(target.snapshot)})
        return Response({"detail": "action must be commit, branch or checkout."}, status=400)
